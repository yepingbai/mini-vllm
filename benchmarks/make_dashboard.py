"""Build the mini-vllm performance dashboard (看板).

The dashboard is a single self-contained HTML file plus a machine-readable
``dashboard.json``.  It is generated **only** from append-only evidence that is
already committed to ``prerelease``:

* ``benchmarks/ledger/*.json``   — one entry per optimization cycle (incl. failures)
* ``benchmarks/results/versions/*/manifest.json`` — one bundle per accepted version

No network, no plotting library, no JavaScript dependency outside the file
itself: it opens with ``file://`` and renders on any machine that can run the
benchmark harness.

Usage::

    python benchmarks/make_dashboard.py
    python benchmarks/make_dashboard.py --out-dir /tmp/dash --no-figs

Outputs::

    benchmarks/results/dashboard/index.html    # the board
    benchmarks/results/dashboard/dashboard.json

``benchmarks/results/figs/*.svg`` are owned by ``benchmarks/make_trend.py`` only:
that report embeds them, and two renderers of the same path is how the committed
SVG silently became the dashboard's variant instead of the trend's.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.make_report import _nice_ticks  # noqa: E402  (kept for figures)
from scripts import ledger_integrity  # noqa: E402

LEDGER = ROOT / "benchmarks" / "ledger"
RESULTS = ROOT / "benchmarks" / "results"
FIGS = RESULTS / "figs"
DASHBOARD = RESULTS / "dashboard"
VERSIONS = RESULTS / "versions"

GATE = 1.03
AA_LOW, AA_HIGH = 0.98, 1.02

#: The cumulative figure is the product of one same-run ABBA ratio per accepted
#: version, each measured against its own predecessor in a different session.
#: It is NOT an end-to-end A/B of the pre-v001 base against the shipped tip.
#: The only same-run endpoint measurement is gate 204001 (base bc0da9d8 ->
#: tip b5cb80b): 2.0127x, median 2.0111, sd 0.0466, bias-corrected 2.0031,
#: 95% CI 1.903-2.107, accuracy 12/12 exact. Evidence lives in
#: gates/204001/no_gate.json key ``endpoint_ab``; tests/test_chain_label.py
#: pins this string to that measurement so it cannot drift.
CHAIN_LABEL = "累计链乘（非端到端）"
CHAIN_NOTE = "逐轮同轮 ABBA 比值连乘，非端到端 A/B；端点实测 2.01×（95% CI 1.90–2.11，gates/204001）"

#: case name -> (label, kind). ``kind`` decides which metric is "primary".
#: compact labels for narrow cards / table headers
SHORT_CASE = {"decode_b1": "B1", "decode_b8": "B8", "prefill_512": "prefill"}

CASES = {
    "decode_b1": ("B1 decode", "tok_s"),
    "decode_b8": ("B8 decode", "tok_s"),
    "prefill_512": ("prefill 512 TTFT", "ttft"),
}

COLORS = {
    "accepted": "#34d399",
    "rejected": "#f87171",
    "inconclusive": "#fbbf24",
    "timeout": "#94a3b8",
    "skipped": "#64748b",
    "gate": "#fbbf24",
    "neutral": "#94a3b8",
    "b1": "#38bdf8",
    "b8": "#a78bfa",
    "prefill": "#f472b6",
    "cumulative": "#2dd4bf",
}

DECISION_LABELS = {
    "accepted": "合入",
    "rejected": "否决",
    "inconclusive": "不确定",
    "timeout": "超时",
    "skipped": "跳过",
}


# --------------------------------------------------------------------------- #
# Loading + model
# --------------------------------------------------------------------------- #


def _num(value):
    try:
        if value is None:
            return None
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _short_sha(sha: str | None) -> str:
    return (sha or "")[:8] or "—"


def accepted_cycle(cycle: dict) -> bool:
    """Re-derive "accepted" from the cycle's own evidence instead of trusting it.

    A ledger row is a *claim*.  Two permanent things are built out of that claim
    — the cumulative chain (each accepted row multiplies every headline number
    forever) and the immutable version bundles under ``results/versions/vNNN``
    (``scripts/version_snapshot.py`` mints one per accepted row) — so the claim
    is re-checked here against the fields the row itself carries.

    Deliberately restricted to fields every legacy row has (``decision``,
    ``perf_index``, ``gates``, ``accuracy``, ``cases``, ``failure_reasons``).
    Reading ``config``/``rounds``/floors would retro-invalidate the v001-v007
    rows, which predate those fields: measured 8/8 legacy accepted rows survive
    this predicate and the chain stays 2.1118050198979734x byte-identical.
    """
    if str(cycle.get("decision") or "") != "accepted":
        return False
    # The bar is part of the definition, not a separate display concern: a row
    # that says "accepted" at 0.97 still multiplies the cumulative chain and can
    # still be frozen into a version bundle, so the release threshold has to be
    # checked here or it is not checked at all.  0/11 archived accepted rows are
    # below 1.03 (lowest 1.0351848503047913, cycle 081008), so this tightens the
    # predicate without retro-invalidating the chain.
    perf_index = _num(cycle.get("perf_index"))
    if perf_index is None or perf_index < GATE:
        return False
    gates = cycle.get("gates") or {}
    if not isinstance(gates, dict):
        return False
    if gates.get("G2_accuracy") is not True or gates.get("G3_performance") is not True:
        return False
    # G1/G4 are tri-state in the archive (null where the gate did not measure
    # them legitimately); only an explicit False contradicts "accepted".
    if gates.get("G4_reproducibility") is False or gates.get("G1_tests") is False:
        return False
    accuracy = cycle.get("accuracy") or {}
    if not isinstance(accuracy, dict) or accuracy.get("passed") is not True:
        return False
    if cycle.get("failure_reasons"):
        return False
    cases = cycle.get("cases") or {}
    for case in CASES:
        record = cases.get(case) or {}
        if record.get("baseline") is None or record.get("candidate") is None:
            return False
    return True


def load_cycles(ledger_dir: Path = LEDGER) -> list[dict]:
    """Read every ledger entry into a flat, chart-ready cycle record."""
    # Fail closed on a corrupt row: the ledger is append-only, so an
    # unparseable row is evidence chain corruption, never a cycle to hide.
    entries = ledger_integrity.load_entries(ledger_dir)
    entries.sort(key=lambda e: (e.get("created_at") or "", e.get("run_id") or e.get("_path")))

    cycles: list[dict] = []
    cumulative = 1.0
    for index, entry in enumerate(entries, start=1):
        decision = str(entry.get("decision") or "unknown")
        perf_index = _num(entry.get("perf_index"))
        reasons = entry.get("failure_reasons")
        reasons = [str(r) for r in reasons] if isinstance(reasons, list) else []

        # A row's ``metrics`` is a hand-authorable field (record_ledger copies
        # ``comparison["metrics"]`` verbatim for the no_gate records, which are
        # written by hand), so a truthy non-dict -- ``"metrics": "none"``, or a
        # list left over from an older shape -- reaches this loop.  ``or {}``
        # covers null and ``{}`` but not those, and ``.get`` on a str raises
        # AttributeError out of the whole board build.  Read the field the way
        # the twelve ``metrics`` readers in scripts/check_evidence.py already
        # read it: a shape that is not a mapping carries no cases.
        metrics = entry.get("metrics") if isinstance(entry.get("metrics"), dict) else {}
        cases: dict[str, dict] = {}
        cv_max = None
        for case in CASES:
            # Same rule one level down: a case value that is not a mapping
            # (``{"decode_b1": "skipped"}``) carries no measurement either.
            block = metrics.get(case)
            block = block if isinstance(block, dict) else {}
            # And one level further: a side that is not a mapping carries no
            # numbers.  ``or {}`` covers absent/null; ``{"baseline": "x"}`` is
            # the same truthy-non-dict shape as ``metrics`` above.
            base = block.get("baseline") if isinstance(block.get("baseline"), dict) else {}
            cand = block.get("candidate") if isinstance(block.get("candidate"), dict) else {}
            kind = CASES[case][1]
            record = {
                "case": case,
                "label": CASES[case][0],
                "kind": kind,
                "baseline": None,
                "candidate": None,
                "ratio": None,
                "cv": None,
            }
            if kind == "tok_s":
                record["baseline"] = _num(base.get("primary_tok_s")) or _num(base.get("out_tok_s"))
                record["candidate"] = _num(cand.get("primary_tok_s")) or _num(cand.get("out_tok_s"))
                record["ratio"] = _num(block.get("ratio_tok_s"))
            else:
                record["baseline"] = _num(base.get("ttft_p50_ms"))
                record["candidate"] = _num(cand.get("ttft_p50_ms"))
                ratio = _num(block.get("ratio_ttft_base_over_candidate"))
                if ratio is None and record["baseline"] and record["candidate"]:
                    ratio = record["baseline"] / record["candidate"]
                record["ratio"] = ratio
            cvs = [v for v in (_num(base.get("primary_tok_s_cv")), _num(cand.get("primary_tok_s_cv"))) if v is not None]
            if kind == "ttft":
                cvs = [v for v in (_num(base.get("ttft_cv")), _num(cand.get("ttft_cv"))) if v is not None]
            if cvs:
                record["cv"] = max(cvs)
                cv_max = record["cv"] if cv_max is None else max(cv_max, record["cv"])
            cases[case] = record

        # The same rule the metrics read above follows: a field whose shape is
        # not the one the writers produce carries nothing.  ``or {}`` covers
        # absent, null and ``{}`` but lets a truthy non-dict through to ``.get``,
        # and ``accuracy``/``candidate``/``baseline``/``gates`` are all written
        # by hand in the no_gate records as well as by record_ledger.
        accuracy = entry.get("accuracy") if isinstance(entry.get("accuracy"), dict) else {}
        candidate = entry.get("candidate") if isinstance(entry.get("candidate"), dict) else {}
        baseline = entry.get("baseline") if isinstance(entry.get("baseline"), dict) else {}
        cycle = {
            "n": index,
            "run_id": str(entry.get("run_id") or entry["_path"].replace(".json", "")),
            "created_at": str(entry.get("created_at") or ""),
            "stamp": _stamp(entry.get("created_at")),
            "decision": decision,
            "decision_label": DECISION_LABELS.get(decision, decision),
            "accepted": False,
            "perf_index": perf_index,
            "cumulative": 0.0,
            "cases": cases,
            "cv_max": cv_max,
            "accuracy": {
                "exact": accuracy.get("exact"),
                "total": accuracy.get("total"),
                "passed": accuracy.get("passed"),
            },
            "proposal_id": str(entry.get("proposal_id") or ""),
            # Carried through for version_snapshot: the manifest used to
            # read cycle.get("agent") off this record, which never had the
            # key, so every frozen bundle recorded agent="" while the
            # ledger row it was frozen from named one.
            "agent": str(entry.get("agent") or ""),
            "branch": str(entry.get("branch") or ""),
            # Carried for version_snapshot: the frozen bundle used to stamp the
            # module constant GATE as the bar the release cleared, so the record
            # cited today's threshold instead of the one the row was judged on.
            "config": entry.get("config") if isinstance(entry.get("config"), dict) else {},
            # Carried for version_snapshot: the frozen bundle used to hardcode
            # baseline_ref="prerelease", so a gate measured against any other ref
            # still froze a manifest claiming prerelease.
            "provenance": entry.get("provenance") if isinstance(entry.get("provenance"), dict) else {},
            "sha": _short_sha(candidate.get("sha")),
            # Carried for version_snapshot: the bundle only ever recorded the
            # 8-char display prefix, so which commit was measured could not be
            # established beyond its first four bytes of hex.
            "sha_full": str(candidate.get("sha") or "").strip(),
            "base_sha": _short_sha(baseline.get("sha")),
            "base_sha_full": str(baseline.get("sha") or "").strip(),
            "reason": str(entry.get("reason") or ""),
            "notes": str(entry.get("notes") or ""),
            "failure_reasons": reasons,
            "gates": entry.get("gates") if isinstance(entry.get("gates"), dict) else {},
            "perf_ok": perf_index is not None and perf_index >= GATE,
        }
        accepted = accepted_cycle(cycle)
        cycle["accepted"] = accepted
        if accepted:
            cumulative *= perf_index
        cycle["cumulative"] = cumulative
        cycles.append(cycle)
    return cycles


def _stamp(created_at) -> str:
    text = str(created_at or "")
    if len(text) >= 16:
        return text[5:16].replace("T", " ")  # MM-DD HH:MM
    return text or "—"


def load_versions(versions_dir: Path = VERSIONS) -> list[dict]:
    versions = []
    for path in sorted(versions_dir.glob("*/manifest.json")):
        # A manifest that is present but unreadable is not "a version we skip":
        # it is a shipped release that would vanish from the board, the live
        # bundle and the release surface a human reads, with nothing printed.
        # Missing (a fresh clone, a test fixture) stays legitimate and simply
        # yields no versions -- the glob finds nothing.
        try:
            manifest = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError) as exc:
            raise ValueError(
                f"version manifest {path} is present but unreadable: {exc}; "
                "refusing to build a dashboard that silently drops a release"
            ) from exc
        if not isinstance(manifest, dict):
            raise ValueError(
                f"version manifest {path} is not a JSON object; refusing to build "
                "a dashboard that silently drops a release"
            )
        manifest["_dir"] = path.parent.name
        versions.append(manifest)
    versions.sort(key=lambda v: (v.get("version") or "", v.get("created_at") or ""))

    index_path = versions_dir / "index.json"
    if index_path.exists():
        try:
            index = json.loads(index_path.read_text())
        except (json.JSONDecodeError, OSError):
            index = {}
        if not isinstance(index, dict):
            index = {}
        known = {v.get("version") for v in versions}
        for item in index.get("versions") or []:
            if not isinstance(item, dict):
                continue
            if item.get("version") not in known:
                versions.append(item)
    versions.sort(key=lambda v: (str(v.get("version") or ""), str(v.get("created_at") or "")))
    return versions


def latest_measured(cycles: list[dict]) -> dict | None:
    for cycle in reversed(cycles):
        if any(cycle["cases"][c]["candidate"] for c in CASES):
            return cycle
    return None


def latest_accepted(cycles: list[dict]) -> dict | None:
    for cycle in reversed(cycles):
        if cycle["accepted"]:
            return cycle
    return None


def git_meta() -> dict:
    def run(*args: str) -> str:
        try:
            out = subprocess.run(
                ["git", "-C", str(ROOT), *args],
                capture_output=True, text=True, timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            return ""
        return out.stdout.strip() if out.returncode == 0 else ""

    return {
        "branch": run("rev-parse", "--abbrev-ref", "HEAD"),
        "head_sha": run("rev-parse", "--short=8", "HEAD"),
        "head_subject": run("log", "-1", "--pretty=%s"),
        "dirty": bool(run("status", "--porcelain")),
    }


# --------------------------------------------------------------------------- #
# SVG chart primitives
# --------------------------------------------------------------------------- #


def _esc(text) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _ticks(low: float, high: float, target: int = 6, ratio: bool = False) -> list[float]:
    """Dense, readable tick list; ``ratio`` snaps to human-friendly ratio steps."""
    if high <= low:
        high = low + 1.0
    if ratio:
        span = high - low
        for step in (0.01, 0.02, 0.025, 0.05, 0.1, 0.2, 0.25, 0.5, 1.0):
            count = span / step
            if 4 <= count <= 11:
                return _tick_range(low, high, step)
    raw = (high - low) / max(target - 1, 1)
    magnitude = 10 ** math.floor(math.log10(raw))
    step = magnitude * 10
    for factor in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if factor * magnitude >= raw:
            step = factor * magnitude
            break
    return _tick_range(low, high, step)


def _tick_range(low: float, high: float, step: float) -> list[float]:
    start = math.floor(low / step) * step
    out: list[float] = []
    value = start
    while value <= high + step * 1e-6:
        if value >= low - step * 1e-6:
            out.append(round(value, 10))
        value += step
        if len(out) > 16:  # pragma: no cover - defensive
            break
    return out


def _fmt_num(value: float, digits: int = 2) -> str:
    if abs(value) >= 100:
        return f"{value:.0f}"
    if abs(value) >= 10:
        return f"{value:.1f}"
    return f"{value:.{digits}f}"


def chart(
    series: list[dict],
    *,
    width: int = 880,
    height: int = 320,
    title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    bands: tuple = (),
    hlines: tuple = (),
    y_zero: bool = False,
    y_pad: float = 0.10,
    value_digits: int = 2,
    unit: str = "",
    x_domain: tuple[float, float] | None = None,
    vlines: tuple = (),
    ratio_axis: bool = False,
) -> str:
    """Dependency-free multi-series chart with hover tooltips.

    ``series`` items: ``{"name", "color", "mode": "line"|"step"|"dots",
    "points": [{"x", "y", "tip"?, "color"?, "decision"?}], "width"?, "dash"?}``.
    """
    pad_l, pad_r, pad_t, pad_b = 58, 18, 30, 44
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    xs, ys = [], []
    for item in series:
        for point in item.get("points") or []:
            y = _num(point.get("y"))
            if y is None:
                continue
            xs.append(float(point["x"]))
            ys.append(y)
    for spec in hlines:
        ys.append(float(spec[0]))
    for y0, y1, *_ in bands:
        ys.extend([float(y0), float(y1)])

    if not xs:
        return (
            f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" '
            f'aria-label="{_esc(title)}"><rect width="{width}" height="{height}" fill="none"/></svg>'
        )

    x_lo, x_hi = (float(x_domain[0]), float(x_domain[1])) if x_domain else (min(xs), max(xs))
    if x_lo == x_hi:
        x_lo, x_hi = x_lo - 0.5, x_hi + 0.5
    y_lo = min(ys)
    y_hi = max(ys)
    span = (y_hi - y_lo) or max(abs(y_hi) * 0.1, 0.1)
    y_lo = 0.0 if y_zero else y_lo - span * y_pad
    y_hi = y_hi + span * y_pad

    tick_values = _ticks(y_lo, y_hi, 6, ratio=ratio_axis)

    def sx(x: float) -> float:
        return pad_l + (x - x_lo) / (x_hi - x_lo) * plot_w

    def sy(y: float) -> float:
        return pad_t + plot_h - (y - y_lo) / (y_hi - y_lo) * plot_h

    parts = [
        f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{_esc(title)}" font-size="11">',
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="transparent"/>',
    ]

    # --- background bands -------------------------------------------------- #
    for band in bands:
        y0, y1, color = band[0], band[1], band[2]
        label = band[3] if len(band) > 3 else ""
        top = sy(max(y0, y1))
        bottom = sy(min(y0, y1))
        parts.append(
            f'<rect x="{pad_l}" y="{top:.1f}" width="{plot_w}" height="{max(bottom - top, 1):.1f}" '
            f'fill="{color}" opacity="0.10"/>'
        )
        if label:
            parts.append(
                f'<text x="{pad_l + plot_w - 6:.0f}" y="{top + 13:.1f}" text-anchor="end" '
                f'fill="{color}" opacity="0.85" font-size="10">{_esc(label)}</text>'
            )

    # --- grid + y ticks ---------------------------------------------------- #
    for tick in tick_values:
        y = sy(tick)
        if y < pad_t - 2 or y > pad_t + plot_h + 2:
            continue
        parts.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" y2="{y:.1f}" '
            f'stroke="currentColor" stroke-opacity="0.10" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{pad_l - 9}" y="{y + 4:.1f}" text-anchor="end" fill="currentColor" '
            f'opacity="0.55">{_fmt_num(tick, value_digits)}</text>'
        )

    # --- horizontal reference lines --------------------------------------- #
    for spec in hlines:
        y_value, label = spec[0], spec[1]
        color = spec[2] if len(spec) > 2 else COLORS["neutral"]
        dash = spec[3] if len(spec) > 3 else "5 4"
        y = sy(float(y_value))
        if y < pad_t - 2 or y > pad_t + plot_h + 2:
            continue
        parts.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" y2="{y:.1f}" '
            f'stroke="{color}" stroke-width="1.2" stroke-dasharray="{dash}" opacity="0.85"/>'
        )
        if label:
            parts.append(
                f'<text x="{pad_l + 6}" y="{y - 6:.1f}" fill="{color}" font-size="10" '
                f'font-weight="600" opacity="0.95">{_esc(label)}</text>'
            )

    # --- vertical markers (e.g. "no measurement since here") ---------------- #
    for spec in vlines:
        x_value = float(spec[0])
        label = spec[1] if len(spec) > 1 else ""
        color = spec[2] if len(spec) > 2 else COLORS["neutral"]
        x = sx(x_value)
        if x < pad_l or x > pad_l + plot_w:
            continue
        parts.append(
            f'<line x1="{x:.1f}" y1="{pad_t}" x2="{x:.1f}" y2="{pad_t + plot_h}" '
            f'stroke="{color}" stroke-width="1" stroke-dasharray="3 4" opacity="0.55"/>'
        )
        if label:
            parts.append(
                f'<text x="{x + 6:.1f}" y="{pad_t + 12:.1f}" fill="{color}" font-size="10" '
                f'opacity="0.75">{_esc(label)}</text>'
            )

    # --- x ticks ----------------------------------------------------------- #
    step = 1 if x_hi - x_lo <= 14 else max(1, int(round((x_hi - x_lo) / 10)))
    tick_x = int(math.ceil(x_lo))
    while tick_x <= x_hi:
        x = sx(tick_x)
        parts.append(
            f'<text x="{x:.1f}" y="{pad_t + plot_h + 19}" text-anchor="middle" '
            f'fill="currentColor" opacity="0.5">{tick_x}</text>'
        )
        tick_x += step
    if xlabel:
        parts.append(
            f'<text x="{pad_l + plot_w / 2:.0f}" y="{height - 6}" text-anchor="middle" '
            f'fill="currentColor" opacity="0.6" font-size="10">{_esc(xlabel)}</text>'
        )
    if ylabel:
        parts.append(
            f'<text transform="translate(14,{pad_t + plot_h / 2:.0f}) rotate(-90)" text-anchor="middle" '
            f'fill="currentColor" opacity="0.6" font-size="10">{_esc(ylabel)}</text>'
        )
    if title:
        parts.append(
            f'<text x="{pad_l}" y="{pad_t - 10}" fill="currentColor" opacity="0.85" '
            f'font-size="12" font-weight="600">{_esc(title)}</text>'
        )

    # --- series ------------------------------------------------------------ #
    for item in series:
        color = item.get("color") or COLORS["neutral"]
        mode = item.get("mode") or "line"
        stroke_w = item.get("width", 2)
        points = [p for p in item.get("points") or [] if _num(p.get("y")) is not None]

        # break the polyline wherever a cycle has no measurement
        segments: list[list[dict]] = []
        for point in points:
            if not segments or segments[-1][-1]["x"] != point["x"] - 1:
                segments.append([point])
            else:
                segments[-1].append(point)

        for segment in segments:
            if mode == "dots" or len(segment) < 2:
                continue
            if mode == "step":
                d, prev = [], None
                for point in segment:
                    px, py = sx(point["x"]), sy(float(point["y"]))
                    if prev is None:
                        d.append(f"M{px:.1f},{py:.1f}")
                    else:
                        d.append(f"L{px:.1f},{prev:.1f}L{px:.1f},{py:.1f}")
                    prev = py
                parts.append(
                    f'<path d="{" ".join(d)}" fill="none" stroke="{color}" stroke-width="{stroke_w}" '
                    f'stroke-linejoin="round" opacity="0.9"/>'
                )
            else:
                d = " ".join(
                    f"{'M' if i == 0 else 'L'}{sx(p['x']):.1f},{sy(float(p['y'])):.1f}"
                    for i, p in enumerate(segment)
                )
                parts.append(
                    f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{stroke_w}" '
                    f'stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="{item.get("dash", "")}" '
                    f'opacity="0.95"/>'
                )

        if mode != "dots":
            for point in points:
                parts.append(
                    f'<circle cx="{sx(point["x"]):.1f}" cy="{sy(float(point["y"])):.1f}" r="2.2" '
                    f'fill="{color}" opacity="0.75"/>'
                )

        # emphasis dots with tooltips
        for point in points:
            y = _num(point.get("y"))
            fill = point.get("color") or color
            radius = point.get("r", 4.2)
            tip = point.get("tip") or f"#{point['x']}: {_fmt_num(y, value_digits)}{unit}"
            cx, cy = sx(point["x"]), sy(y)
            parts.append(
                f'<circle class="pt" cx="{cx:.1f}" cy="{cy:.1f}" r="{radius}" fill="{fill}" '
                f'stroke="#0b1016" stroke-width="1" data-tip="{_esc(tip)}">'
                f'<title>{_esc(tip)}</title></circle>'
            )
            parts.append(
                f'<circle class="hit" cx="{cx:.1f}" cy="{cy:.1f}" r="11" fill="transparent" data-tip="{_esc(tip)}"/>'
            )

    parts.append("</svg>")
    return "".join(parts)


# --------------------------------------------------------------------------- #
# HTML blocks
# --------------------------------------------------------------------------- #


def _legend(items: list[tuple[str, str, str]]) -> str:
    out = ['<div class="legend">']
    for label, color, shape in items:
        out.append(
            f'<span class="legend-item"><i class="sw {shape}" style="--c:{color}"></i>{_esc(label)}</span>'
        )
    out.append("</div>")
    return "".join(out)


def _kpi(label: str, value: str, note: str = "", delta: str = "", tone: str = "flat") -> str:
    delta_html = f'<span class="delta {tone}">{_esc(delta)}</span>' if delta else ""
    return (
        f'<div class="kpi"><div class="kpi-label">{_esc(label)}</div>'
        f'<div class="kpi-value">{_esc(value)}{delta_html}</div>'
        f'<div class="kpi-note">{_esc(note)}</div></div>'
    )


def _ratio_color(ratio: float | None) -> str:
    if ratio is None:
        return "transparent"
    if ratio >= 1.10:
        return "rgba(52,211,153,0.55)"
    if ratio >= 1.03:
        return "rgba(52,211,153,0.30)"
    if ratio >= 1.0:
        return "rgba(45,212,191,0.16)"
    if ratio >= 0.97:
        return "rgba(251,191,36,0.22)"
    if ratio >= 0.92:
        return "rgba(248,113,113,0.24)"
    return "rgba(248,113,113,0.45)"


def _heatmap(cycles: list[dict], limit: int = 40) -> str:
    shown = cycles[-limit:]
    header = "".join(
        f'<th title="{_esc(c["run_id"])} · {_esc(c["stamp"])}">#{c["n"]}</th>' for c in shown
    )
    rows = []
    for case in CASES:
        cells = []
        for cycle in shown:
            record = cycle["cases"][case]
            ratio = record["ratio"]
            text = "—" if ratio is None else f"{ratio:.2f}"
            title = (
                f'#{cycle["n"]} {cycle["run_id"]} · {CASES[case][0]} · '
                f'{record["baseline"]} → {record["candidate"]}'
            )
            cells.append(
                f'<td style="background:{_ratio_color(ratio)}" data-tip="{_esc(title)}">'
                f"{text}</td>"
            )
        rows.append(
            f'<tr><th class="rowhead">{_esc(CASES[case][0])}</th>{"".join(cells)}</tr>'
        )
    decision_row = "".join(
        f'<td><span class="mini-dot" style="--c:{COLORS.get(c["decision"], COLORS["neutral"])}" '
        f'title="{_esc(c["decision_label"])}"></span></td>'
        for c in shown
    )
    rows.append(f'<tr><th class="rowhead">决策</th>{decision_row}</tr>')
    return (
        f'<div class="heat-wrap"><table class="heat"><thead><tr><th></th>{header}</tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )


def _timeline(cycles: list[dict]) -> str:
    chips = []
    for cycle in reversed(cycles):
        color = COLORS.get(cycle["decision"], COLORS["neutral"])
        perf = "—" if cycle["perf_index"] is None else f'{cycle["perf_index"]:.3f}'
        chips.append(
            f'<a class="chip {cycle["decision"]}" href="#cycle-{_esc(cycle["run_id"])}" '
            f'data-tip="#{cycle["n"]} {cycle["run_id"]} · {cycle["decision_label"]} · perf_index {perf}" '
            f'style="--c:{color}"><b>{cycle["run_id"]}</b><span>{perf}</span></a>'
        )
    return f'<div class="chips">{"".join(chips)}</div>'


def _versions(versions: list[dict]) -> str:
    if not versions:
        return '<p class="empty">还没有版本快照。合入后运行 <code>python scripts/prelease_publish.py</code> 生成。</p>'
    cards = []
    for version in reversed(versions):
        cases = version.get("cases") or {}
        perf = _num(version.get("perf_index"))
        cumulative = _num(version.get("cumulative"))
        cells = []
        for case in CASES:
            block = cases.get(case) or {}
            ratio = _num(block.get("ratio"))
            cand = _num(block.get("candidate"))
            cells.append(
                f'<div class="vcase"><span>{_esc(SHORT_CASE[case])}</span>'
                f'<b>{_fmt_num(cand, 1) if cand is not None else "—"}</b>'
                f'<i style="color:{COLORS.get("accepted") if (ratio or 0) >= 1 else COLORS["rejected"]}">'
                f'{"" if ratio is None else f"×{ratio:.3f}"}</i></div>'
            )
        link = f'../versions/{_esc(version.get("_dir") or version.get("version"))}/dashboard.html'
        cards.append(
            f'<article class="vcard">'
            f'<header><span class="vtag">{_esc(version.get("version") or "?")}</span>'
            f'<span class="vsha">{_esc(_short_sha(version.get("candidate_sha")))}</span></header>'
            f'<h3>{_esc(version.get("run_id") or "")} · ×{_fmt_num(perf or 0, 3)}</h3>'
            f'<p class="vsub">{_esc((version.get("created_at") or "")[:16].replace("T", " "))}'
            f' · 累计 {_fmt_num(cumulative or 0, 3)}×</p>'
            f'<div class="vcases">{"".join(cells)}</div>'
            f'<footer><a href="{link}">版本快照 →</a>'
            f'<span>{_esc(version.get("proposal_id") or "")}</span></footer>'
            f"</article>"
        )
    return f'<div class="vcards">{"".join(cards)}</div>'


def _table(cycles: list[dict]) -> str:
    head = (
        "<thead><tr>"
        "<th>#</th><th>cycle</th><th>时间</th><th>决策</th><th>perf_index</th>"
        "<th>B1 tok/s</th><th>B8 tok/s</th><th>prefill TTFT</th><th>max CV</th><th>精度</th><th>原因</th>"
        "</tr></thead>"
    )
    rows = []
    for cycle in reversed(cycles):
        color = COLORS.get(cycle["decision"], COLORS["neutral"])
        perf = "—" if cycle["perf_index"] is None else f'{cycle["perf_index"]:.3f}'
        perf_cls = "ok" if cycle["perf_ok"] else ("na" if cycle["perf_index"] is None else "bad")
        b1 = cycle["cases"]["decode_b1"]
        b8 = cycle["cases"]["decode_b8"]
        pf = cycle["cases"]["prefill_512"]
        cv = cycle["cv_max"]
        cv_text = "—" if cv is None else f"{cv * 100:.1f}%"
        cv_cls = "bad" if cv is not None and cv > 0.08 else ""
        acc = cycle["accuracy"]
        acc_text = "—" if acc.get("exact") is None else f'{acc.get("exact")}/{acc.get("total")}'
        reason = (cycle["reason"] or "").strip()
        reason_short = reason[:150] + ("…" if len(reason) > 150 else "")
        rows.append(
            f'<tr id="cycle-{_esc(cycle["run_id"])}" class="row {cycle["decision"]}" data-decision="{cycle["decision"]}">'
            f'<td class="num">{cycle["n"]}</td>'
            f'<td class="mono"><a href="#cycle-{_esc(cycle["run_id"])}">{_esc(cycle["run_id"])}</a></td>'
            f'<td class="mono muted">{_esc(cycle["stamp"])}</td>'
            f'<td><span class="pill" style="--c:{color}">{_esc(cycle["decision_label"])}</span></td>'
            f'<td class="num {perf_cls}">{perf}</td>'
            f'<td class="num">{_range(b1)}</td>'
            f'<td class="num">{_range(b8)}</td>'
            f'<td class="num">{_range(pf, digits=0)}</td>'
            f'<td class="num {cv_cls}">{cv_text}</td>'
            f'<td class="num">{acc_text}</td>'
            f'<td class="reason" title="{_esc(reason)}">{_esc(reason_short)}</td>'
            "</tr>"
        )
    return f'<div class="table-wrap"><table class="cycles">{head}<tbody>{"".join(rows)}</tbody></table></div>'


def _range(record: dict, digits: int = 2) -> str:
    base, cand = record["baseline"], record["candidate"]
    if base is None or cand is None:
        return "—"
    arrow = "→"
    cls = ""
    ratio = record["ratio"]
    if ratio is not None:
        cls = "up" if ratio > 1.001 else ("down" if ratio < 0.999 else "")
    return (
        f'<span class="muted">{_fmt_num(base, digits)}</span> {arrow} '
        f'<span class="{cls}">{_fmt_num(cand, digits)}</span>'
    )


def _case_tip(cycle: dict, record: dict, case: str) -> str:
    ratio = record.get("ratio")
    head = f'#{cycle["n"]} {cycle["run_id"]} {cycle["decision_label"]} · {CASES[case][0]}'
    if record["baseline"] is None or record["candidate"] is None:
        return head
    unit = "" if case == "prefill_512" else " tok/s"
    text = f'{head} · {record["baseline"]:.2f} → {record["candidate"]:.2f}{unit}'
    if ratio is not None:
        text += f' (×{ratio:.3f})'
    return text


def _fill(template: str, **values) -> str:
    out = template
    for key, value in values.items():
        out = out.replace("@@%s@@" % key, str(value))
    leftover = sorted(set(re.findall(r"@@([a-z_]+)@@", out)))
    if leftover:
        raise ValueError(f"unfilled dashboard placeholders: {leftover}")
    return out


# --------------------------------------------------------------------------- #
# Page assembly
# --------------------------------------------------------------------------- #


def build_model(cycles: list[dict], versions: list[dict], meta: dict) -> dict:
    # The headline speaks about the *released* level, so it is the newest row
    # that was actually accepted, not merely the newest row that happened to
    # measure something.  Until cycle 055559 this read ``latest_measured``, so a
    # rejected experiment (run 130001, B8 82.38) owned the B1/B8/prefill cards
    # while the last accepted release (run 033005, B8 78.76) was 4.6% slower on
    # the same page that PERF_TREND.md already printed correctly.  The fallback
    # keeps the old behaviour for an archive with no accepted row at all.
    measured = latest_accepted(cycles) or latest_measured(cycles)
    accepted = [c for c in cycles if c["accepted"]]
    first = cycles[0] if cycles else None

    def case_value(cycle: dict | None, case: str, side: str = "candidate"):
        if not cycle:
            return None
        return cycle["cases"][case][side]

    def delta_pct(cycle: dict | None, case: str) -> str:
        if not cycle or not first:
            return ""
        now = case_value(cycle, case)
        before = case_value(first, case)
        if not now or not before:
            return ""
        change = now / before - 1.0
        return f"{change * 100:+.1f}% vs #1"

    cumulative = cycles[-1]["cumulative"] if cycles else 1.0
    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "git": meta,
        "model": "Qwen3-0.6B",
        "contract": {"threads": 8, "dtype": "float32", "device": "cpu", "gate": GATE},
        "cycles": cycles,
        "versions": versions,
        "summary": {
            "cycles": len(cycles),
            "accepted": len(accepted),
            "cumulative": cumulative,
            "latest_perf_index": measured["perf_index"] if measured else None,
            "latest_cycle": measured["run_id"] if measured else None,
            "b1": case_value(measured, "decode_b1"),
            "b8": case_value(measured, "decode_b8"),
            "prefill_ms": case_value(measured, "prefill_512"),
            "b1_delta": delta_pct(measured, "decode_b1"),
            "b8_delta": delta_pct(measured, "decode_b8"),
            "prefill_delta": delta_pct(measured, "prefill_512"),
        },
    }


def render_html(model: dict, *, title: str = "mini-vllm · CPU 性能看板", subtitle: str = "") -> str:
    cycles = model["cycles"]
    versions = model["versions"]
    meta = model["git"]
    summary = model["summary"]

    accepted_points, rejected_points, inconclusive_points = [], [], []
    for cycle in cycles:
        if cycle["perf_index"] is None:
            continue
        tip = (
            f'#{cycle["n"]} {cycle["run_id"]} · {cycle["decision_label"]} · '
            f'perf_index {cycle["perf_index"]:.4f} · {cycle["stamp"]}'
        )
        point = {
            "x": cycle["n"],
            "y": cycle["perf_index"],
            "tip": tip,
            "color": COLORS.get(cycle["decision"], COLORS["neutral"]),
            "r": 4.8 if cycle["accepted"] else 3.6,
        }
        {"accepted": accepted_points, "rejected": rejected_points}.get(
            cycle["decision"], inconclusive_points
        ).append(point)

    measured_line = [
        {"x": c["n"], "y": c["perf_index"]}
        for c in cycles
        if c["perf_index"] is not None and c["accepted"]
    ]
    cycle_span = max((c["n"] for c in cycles), default=1)
    measured_cycles = [c["n"] for c in cycles if any(c["cases"][k]["candidate"] is not None for k in CASES)]
    last_measured = max(measured_cycles) if measured_cycles else 0
    tail_gap = cycle_span - last_measured
    tail_marks = (
        ((last_measured + 0.5, f"此后 {tail_gap} 轮未测", COLORS["neutral"]),)
        if tail_gap > 0
        else ()
    )

    perf_chart = chart(
        [
            {"name": "measured", "color": "#334155", "mode": "line", "width": 1.4,
             "points": [{"x": c["n"], "y": c["perf_index"]} for c in cycles if c["perf_index"] is not None]},
            {"name": "accepted", "color": COLORS["accepted"], "mode": "dots", "points": accepted_points},
            {"name": "rejected", "color": COLORS["rejected"], "mode": "dots", "points": rejected_points},
            {"name": "inconclusive", "color": COLORS["inconclusive"], "mode": "dots", "points": inconclusive_points},
        ],
        height=340,
        title="",
        xlabel="优化周期 (cycle #)",
        ylabel="perf_index vs 当轮 baseline",
        bands=((AA_LOW, AA_HIGH, COLORS["neutral"], "A/A 噪声带 0.98–1.02"),),
        hlines=(
            (GATE, f"门禁 G3 ≥ {GATE}", COLORS["gate"], "6 3"),
            (1.0, "持平 1.00", "#475569", "2 4"),
        ),
        value_digits=2,
        x_domain=(1, cycle_span),
        vlines=tail_marks,
        ratio_axis=True,
    )

    def throughput_chart(case: str, color: str) -> str:
        base_points, cand_points = [], []
        for cycle in cycles:
            record = cycle["cases"][case]
            if record["baseline"] is None:
                continue
            base_points.append({
                "x": cycle["n"], "y": record["baseline"], "color": "#475569", "r": 2.0,
                "tip": f'#{cycle["n"]} baseline {record["baseline"]:.2f}',
            })
            if record["candidate"] is not None:
                cand_points.append({
                    "x": cycle["n"], "y": record["candidate"],
                    "color": COLORS.get(cycle["decision"], COLORS["neutral"]),
                    "r": 4.0,
                    "tip": _case_tip(cycle, record, case),
                })
        unit = " tok/s" if case != "prefill_512" else " ms"
        return chart(
            [
                {"name": "baseline", "color": "#475569", "mode": "dots", "width": 1.2, "points": base_points},
                {"name": "candidate", "color": color, "mode": "line", "width": 2.2, "points": cand_points},
            ],
            height=250,
            x_domain=(1, cycle_span),
            title=CASES[case][0],
            xlabel="cycle #",
            ylabel=("tok/s" if case != "prefill_512" else "TTFT p50 (ms)"),
            value_digits=0 if case == "prefill_512" else 1,
            unit=unit,
            vlines=tail_marks,
        )

    cumulative_chart = chart(
        [
            {
                "name": "cumulative", "color": COLORS["cumulative"], "mode": "step", "width": 2.2,
                "points": [
                    {"x": c["n"], "y": c["cumulative"], "tip": f'#{c["n"]} 累计 {c["cumulative"]:.4f}×'}
                    for c in cycles
                ],
            }
        ],
        height=260,
        title="accepted 累计加速（几何链乘）",
        xlabel="cycle #",
        ylabel="×",
        y_zero=True,
        value_digits=2,
        x_domain=(1, cycle_span),
        ratio_axis=True,
    )

    kpis = "".join([
        _kpi(CHAIN_LABEL, f'{summary["cumulative"]:.3f}×', f'{summary["accepted"]} 版同轮比值连乘 · 端点实测 2.01×'),
        _kpi("B1 decode", _fmt_num(summary["b1"] or 0, 2) + " tok/s", "单请求解码吞吐", summary["b1_delta"],
             "up" if (summary["b1_delta"] or "").startswith("+") else "down"),
        _kpi("B8 decode", _fmt_num(summary["b8"] or 0, 2) + " tok/s", "8 路并发解码吞吐", summary["b8_delta"],
             "up" if (summary["b8_delta"] or "").startswith("+") else "down"),
        _kpi("prefill 512", _fmt_num(summary["prefill_ms"] or 0, 0) + " ms", "TTFT p50 · 512 token prompt",
             summary["prefill_delta"], "up" if (summary["prefill_delta"] or "").startswith("-") else "down"),
        _kpi("合入 / 总轮次", f'{summary["accepted"]} / {summary["cycles"]}',
             f'门禁 perf_index ≥ {GATE} · 单变量'),
        _kpi("当前 prerelease", meta.get("head_sha") or "—", (meta.get("head_subject") or "")[:46]),
    ])

    version_cards = _versions(versions)
    latest_version = versions[-1] if versions else None

    subtitle = subtitle or (
        f'{meta.get("branch") or "prerelease"} @ {meta.get("head_sha") or "—"} · '
        f'Qwen3-0.6B · fp32 · 8 threads · 门禁 perf_index ≥ {GATE}'
    )

    body = _fill(
        _PAGE,
        title=_esc(title),
        subtitle=_esc(subtitle),
        generated=_esc(model["generated_at"]),
        cycle_count=summary["cycles"],
        kpis=kpis,
        perf_chart=perf_chart,
        perf_legend=_legend([
            ("合入", COLORS["accepted"], "dot"),
            ("否决", COLORS["rejected"], "dot"),
            ("不确定", COLORS["inconclusive"], "dot"),
            ("门禁线", COLORS["gate"], "line"),
            ("A/A 噪声带", COLORS["neutral"], "band"),
        ]),
        b1_chart=throughput_chart("decode_b1", COLORS["b1"]),
        b8_chart=throughput_chart("decode_b8", COLORS["b8"]),
        prefill_chart=throughput_chart("prefill_512", COLORS["prefill"]),
        cumulative_chart=cumulative_chart,
        heatmap=_heatmap(cycles),
        timeline=_timeline(cycles),
        versions=version_cards,
        table=_table(cycles),
        latest_version=_esc((latest_version or {}).get("version") or "—"),
        latest_version_run=_esc((latest_version or {}).get("run_id") or "—"),
    )
    return body


# --------------------------------------------------------------------------- #
# Writing
# --------------------------------------------------------------------------- #


def write_dashboard(
    *,
    out_dir: Path = DASHBOARD,
    ledger_dir: Path = LEDGER,
    versions_dir: Path = VERSIONS,
    figs: bool = True,
    title: str = "mini-vllm · CPU 性能看板",
    subtitle: str = "",
    meta: dict | None = None,
) -> dict:
    cycles = load_cycles(ledger_dir)
    versions = load_versions(versions_dir)
    model = build_model(cycles, versions, meta or git_meta())

    out_dir.mkdir(parents=True, exist_ok=True)
    html = render_html(model, title=title, subtitle=subtitle)
    (out_dir / "index.html").write_text(html)

    compact = {
        "generated_at": model["generated_at"],
        "git": {k: v for k, v in model["git"].items() if k != "dirty"},
        "summary": model["summary"],
        "cycles": [
            {
                "n": c["n"],
                "run_id": c["run_id"],
                "created_at": c["created_at"],
                "decision": c["decision"],
                "perf_index": c["perf_index"],
                "cumulative": c["cumulative"],
                "b1": c["cases"]["decode_b1"]["candidate"],
                "b8": c["cases"]["decode_b8"]["candidate"],
                "prefill_ms": c["cases"]["prefill_512"]["candidate"],
                "perf_ok": c["perf_ok"],
            }
            for c in cycles
        ],
        "versions": [
            {
                "version": v.get("version"),
                "run_id": v.get("run_id"),
                "created_at": v.get("created_at"),
                "perf_index": v.get("perf_index"),
                "cumulative": v.get("cumulative"),
                "candidate_sha": v.get("candidate_sha"),
            }
            for v in versions
        ],
    }
    (out_dir / "dashboard.json").write_text(json.dumps(compact, ensure_ascii=False, indent=1) + "\n")

    # ``figs`` is kept for CLI compatibility but no longer writes anything:
    # ``benchmarks/results/figs/*.svg`` has exactly one owner, make_trend.py.
    # The dashboard embeds its own SVG inline in index.html instead.

    return {
        "cycles": len(cycles),
        "versions": len(versions),
        "html": str(out_dir / "index.html"),
        "summary": model["summary"],
        "model": model,
    }


def _standalone(svg: str) -> str:
    return (
        svg.replace(
            '<svg class="chart"',
            '<svg xmlns="http://www.w3.org/2000/svg" style="background:#0b1016;color:#e6edf3"',
            1,
        )
    )


def perf_figure(model: dict) -> str:
    cycles = model["cycles"]
    points = []
    for cycle in cycles:
        if cycle["perf_index"] is None:
            continue
        points.append({
            "x": cycle["n"],
            "y": cycle["perf_index"],
            "color": COLORS.get(cycle["decision"], COLORS["neutral"]),
        })
    return chart(
        [
            {"name": "perf", "color": "#334155", "mode": "line", "width": 1.4,
             "points": [{"x": c["n"], "y": c["perf_index"]} for c in cycles if c["perf_index"] is not None]},
            {"name": "dots", "color": COLORS["accepted"], "mode": "dots", "points": points},
        ],
        height=340, xlabel="cycle #", ylabel="perf_index", value_digits=2,
        hlines=((GATE, f"gate ≥ {GATE}", COLORS["gate"], "6 3"), (1.0, "1.00", "#475569", "2 4")),
    )


def absolute_figure(model: dict) -> str:
    cycles = model["cycles"]
    series = []
    for case, color in (("decode_b1", COLORS["b1"]), ("decode_b8", COLORS["b8"])):
        series.append({
            "name": case, "color": color, "mode": "line", "width": 2,
            "points": [
                {"x": c["n"], "y": c["cases"][case]["candidate"]}
                for c in cycles if c["cases"][case]["candidate"] is not None
            ],
        })
    return chart(
        series, height=340, xlabel="cycle #", ylabel="tok/s", value_digits=1,
        title="decode 吞吐 (candidate)",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", default=str(DASHBOARD))
    parser.add_argument("--ledger-dir", default=str(LEDGER))
    parser.add_argument("--versions-dir", default=str(VERSIONS))
    parser.add_argument("--no-figs", action="store_true", help="skip benchmarks/results/figs/*.svg")
    parser.add_argument("--title", default="mini-vllm · CPU 性能看板")
    parser.add_argument("--subtitle", default="")
    args = parser.parse_args(argv)

    result = write_dashboard(
        out_dir=Path(args.out_dir),
        ledger_dir=Path(args.ledger_dir),
        versions_dir=Path(args.versions_dir),
        figs=not args.no_figs,
        title=args.title,
        subtitle=args.subtitle,
    )
    print(
        f"dashboard: {result['html']}  "
        f"({result['cycles']} cycles, {result['versions']} versions)"
    )
    return 0


# --------------------------------------------------------------------------- #
# Page template
# --------------------------------------------------------------------------- #

_CSS = r"""
:root{
  --bg:#0b1016; --panel:#111a23; --panel2:#0e1721; --line:#1e2b39;
  --text:#e6edf3; --muted:#8b9bb0; --dim:#5b6b7f;
  --green:#34d399; --red:#f87171; --amber:#fbbf24; --cyan:#38bdf8; --violet:#a78bfa;
  --mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,"Liberation Mono",monospace;
}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{
  background:
    radial-gradient(1200px 600px at 12% -10%, rgba(56,189,248,.08), transparent 60%),
    radial-gradient(900px 500px at 95% 0%, rgba(167,139,250,.07), transparent 55%),
    var(--bg);
  color:var(--text);
  font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",Roboto,sans-serif;
  font-size:14px; line-height:1.55; -webkit-font-smoothing:antialiased;
}
a{color:inherit;text-decoration:none}
.top{
  display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;
  padding:22px 30px 14px;
}
.brand{display:flex;align-items:baseline;gap:10px;font-size:19px;font-weight:650;letter-spacing:.2px}
.brand .dot{width:9px;height:9px;border-radius:50%;background:var(--green);box-shadow:0 0 0 4px rgba(52,211,153,.14);align-self:center}
.brand .sub{font-size:13px;font-weight:450;color:var(--muted)}
.top-meta{display:flex;gap:10px;align-items:center;flex-wrap:wrap;font-size:12px;color:var(--muted)}
.badge{
  border:1px solid var(--line);background:rgba(17,26,35,.7);border-radius:999px;
  padding:5px 12px;display:inline-flex;gap:7px;align-items:center;white-space:nowrap
}
.badge b{color:var(--text);font-weight:600}
.badge .live{width:7px;height:7px;border-radius:50%;background:var(--green);animation:pulse 2.4s infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.35}}
main{padding:0 30px 46px;max-width:1560px;margin:0 auto}
h2{font-size:13px;text-transform:uppercase;letter-spacing:.14em;color:var(--muted);font-weight:600;margin:26px 0 10px}
.panel{
  background:linear-gradient(180deg,rgba(17,26,35,.95),rgba(14,23,33,.95));
  border:1px solid var(--line);border-radius:14px;padding:18px 20px;position:relative;overflow:hidden;
}
.panel > .head{display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:6px}
.panel h3{margin:0;font-size:15px;font-weight:600}
.panel .hint{font-size:12px;color:var(--dim)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-top:4px}
.kpi{
  background:linear-gradient(180deg,rgba(17,26,35,.95),rgba(14,23,33,.88));
  border:1px solid var(--line);border-radius:14px;padding:14px 16px;min-height:104px;
  display:flex;flex-direction:column;justify-content:center;gap:2px;
}
.kpi-label{font-size:12px;color:var(--muted);letter-spacing:.02em}
.kpi-value{font-size:24px;font-weight:650;font-variant-numeric:tabular-nums;letter-spacing:-.3px;display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.kpi-note{font-size:11.5px;color:var(--dim)}
.delta{font-size:12px;font-weight:600;padding:1px 7px;border-radius:999px}
.delta.up{color:var(--green);background:rgba(52,211,153,.12)}
.delta.down{color:var(--red);background:rgba(248,113,113,.12)}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(430px,1fr));gap:14px}
.chart-wrap{width:100%;overflow:hidden}
svg.chart{width:100%;height:auto;display:block;color:var(--text);overflow:visible}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:var(--muted);padding:2px 0 8px}
.legend-item{display:inline-flex;align-items:center;gap:6px}
.sw{width:9px;height:9px;display:inline-block;border-radius:2px;background:var(--c)}
.sw.dot{border-radius:50%}
.sw.line{height:3px;width:14px;border-radius:2px}
.sw.band{width:14px;height:9px;opacity:.35}
.heat-wrap{overflow-x:auto;padding-bottom:4px}
table.heat{border-collapse:separate;border-spacing:2px;font-size:11px;font-variant-numeric:tabular-nums;width:max-content}
table.heat th{color:var(--dim);font-weight:500;font-size:10.5px;text-align:center;padding:2px 3px;position:sticky;top:0}
table.heat th.rowhead{text-align:left;color:var(--muted);font-weight:600;white-space:nowrap;padding-right:8px;position:static}
table.heat td{color:#dbe6f0;text-align:center;padding:5px 6px;border-radius:4px;min-width:32px;white-space:nowrap;cursor:default}
.mini-dot{width:7px;height:7px;border-radius:50%;background:var(--c);display:inline-block}
.chips{display:flex;gap:6px;flex-wrap:wrap;max-height:132px;overflow-y:auto;padding-right:4px}
.chip{
  display:inline-flex;align-items:center;gap:6px;border:1px solid var(--line);border-radius:8px;
  padding:4px 8px;font-size:11px;font-family:var(--mono);color:var(--muted);
  background:rgba(17,26,35,.6);border-left:3px solid var(--c);transition:transform .12s ease,background .12s
}
.chip b{color:var(--text);font-weight:600}
.chip span{color:var(--muted)}
.chip.accepted{background:rgba(52,211,153,.08)}
.chip.accepted span{color:var(--green)}
.chip.rejected span{color:var(--red)}
.chip:hover{transform:translateY(-1px);background:rgba(56,189,248,.1)}
.vcards{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px}
.vcard{border:1px solid var(--line);border-radius:12px;padding:13px 15px;background:rgba(14,23,33,.8);transition:border-color .15s}
.vcard:hover{border-color:#2b4055}
.vcard header{display:flex;justify-content:space-between;font-family:var(--mono);font-size:11px;color:var(--muted)}
.vtag{color:var(--green);font-weight:700;letter-spacing:.06em}
.vcard h3{margin:6px 0 0;font-size:15px;font-weight:600;font-variant-numeric:tabular-nums}
.vsub{margin:2px 0 10px;font-size:11.5px;color:var(--dim);font-family:var(--mono)}
.vcases{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin-bottom:10px}
.vcase{display:flex;flex-direction:column;font-size:10.5px;color:var(--muted);border:1px solid var(--line);border-radius:7px;padding:5px 7px}
.vcase b{font-size:13px;color:var(--text);font-variant-numeric:tabular-nums;font-weight:600}
.vcase i{font-style:normal;font-size:10.5px;font-variant-numeric:tabular-nums}
.vcard footer{display:flex;justify-content:space-between;font-size:11px;color:var(--dim)}
.vcard footer a{color:var(--cyan)}
.chart-note{margin:6px 0 0;padding:0 4px 8px;font-size:11px;color:var(--dim)}
.chart-note b{color:#9fb3c8;font-weight:600}
.table-wrap{max-height:520px;overflow:auto;border:1px solid var(--line);border-radius:12px}
table.cycles{border-collapse:collapse;width:100%;font-size:12px}
table.cycles thead th{
  position:sticky;top:0;background:#0d1620;color:var(--muted);font-weight:600;text-align:left;
  padding:9px 10px;border-bottom:1px solid var(--line);white-space:nowrap;z-index:2;font-size:11px;letter-spacing:.03em
}
table.cycles td{padding:7px 10px;border-bottom:1px solid rgba(30,43,57,.55);vertical-align:top}
table.cycles tbody tr:hover{background:rgba(56,189,248,.06)}
table.cycles tr.accepted{background:rgba(52,211,153,.045)}
.num{font-variant-numeric:tabular-nums;white-space:nowrap}
.mono{font-family:var(--mono)}
.muted{color:var(--muted)}
td.up{color:var(--green)}
td.down{color:var(--red)}
td.ok{color:var(--green);font-weight:600}
td.bad{color:var(--red);font-weight:600}
td.na{color:var(--dim)}
.reason{color:var(--muted);font-size:11.5px;min-width:280px;max-width:520px}
.pill{display:inline-block;padding:2px 9px;border-radius:999px;font-size:11px;color:var(--c);background:color-mix(in srgb,var(--c) 12%,transparent);border:1px solid color-mix(in srgb,var(--c) 30%,transparent);white-space:nowrap}
.empty{color:var(--dim);font-size:12.5px}
code{font-family:var(--mono);font-size:11.5px;background:rgba(56,189,248,.1);padding:1px 5px;border-radius:4px;color:#bae6fd}
footer.page{margin-top:26px;color:var(--dim);font-size:11.5px;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
.filters{display:flex;gap:6px;flex-wrap:wrap}
.filters button{
  border:1px solid var(--line);background:rgba(17,26,35,.7);color:var(--muted);border-radius:8px;
  padding:5px 11px;font-size:11.5px;cursor:pointer;font-family:inherit;transition:all .12s
}
.filters button:hover{color:var(--text);border-color:#2b4055}
.filters button.active{background:rgba(56,189,248,.14);border-color:rgba(56,189,248,.45);color:#bae6fd}
#tip{
  position:fixed;pointer-events:none;z-index:99;max-width:340px;
  background:#0a121b;border:1px solid #29405a;border-radius:8px;padding:7px 10px;
  font-size:11.5px;line-height:1.45;color:#dbe6f0;font-family:var(--mono);
  box-shadow:0 10px 26px rgba(0,0,0,.55);opacity:0;transform:translateY(4px);transition:opacity .1s,transform .1s
}
#tip.show{opacity:1;transform:translateY(0)}
@media (max-width:640px){
  main{padding:0 14px 30px}.top{padding:16px 14px 10px}.kpi-value{font-size:20px}
}
@media print{
  body{background:#fff;color:#111}
  .panel,.kpi,.vcard{background:#fff;border-color:#ddd}
  .top-meta{color:#444}
}
"""

_JS = r"""
(function(){
  var tip = document.getElementById('tip');
  function move(e){
    var pad = 14, x = e.clientX + pad, y = e.clientY + pad;
    var w = tip.offsetWidth, h = tip.offsetHeight;
    if (x + w > window.innerWidth - 8) x = e.clientX - w - pad;
    if (y + h > window.innerHeight - 8) y = e.clientY - h - pad;
    tip.style.left = x + 'px'; tip.style.top = y + 'px';
  }
  document.querySelectorAll('[data-tip]').forEach(function(el){
    el.addEventListener('mouseenter', function(e){
      tip.textContent = el.getAttribute('data-tip');
      tip.classList.add('show'); move(e);
    });
    el.addEventListener('mousemove', move);
    el.addEventListener('mouseleave', function(){ tip.classList.remove('show'); });
  });

  // decision filter on the cycle table
  var buttons = document.querySelectorAll('.filters button');
  buttons.forEach(function(btn){
    btn.addEventListener('click', function(){
      var want = btn.getAttribute('data-filter');
      buttons.forEach(function(b){ b.classList.toggle('active', b === btn); });
      document.querySelectorAll('table.cycles tbody tr').forEach(function(row){
        var show = want === 'all' || row.getAttribute('data-decision') === want;
        row.style.display = show ? '' : 'none';
      });
    });
  });

  // auto refresh when served over http (file:// keeps the static snapshot)
  if (location.protocol === 'http:' || location.protocol === 'https:') {
    setTimeout(function(){ location.reload(); }, 120000);
  }
})();
"""

_PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>@@title@@</title>
<style>__CSS__</style>
</head>
<body>
<header class="top">
  <div class="brand"><span class="dot"></span>mini-vllm<span class="sub">CPU 性能看板</span></div>
  <div class="top-meta">
    <span class="badge"><span class="live"></span><b>prerelease</b> 唯一数据源</span>
    <span class="badge">@@subtitle@@</span>
    <span class="badge">生成于 <b>@@generated@@</b></span>
  </div>
</header>
<main>
  <section class="kpis">@@kpis@@</section>

  <h2>性能优化曲线</h2>
  <section class="panel">
    <div class="head">
      <h3>每个周期的 perf_index（相对当轮 baseline）</h3>
      <span class="hint">@@cycle_count@@ 个周期 · 失败轮次同样入图，不挑数据</span>
    </div>
    @@perf_legend@@
    <div class="chart-wrap">@@perf_chart@@</div>
    <p class="hint">读数：每个点都是<strong>当轮 ABBA 成对比较</strong>的比值，不是跨历史绝对值的比较；
      perf_index 为 B1 / B8 / prefill 三项几何平均，单项刷分会被其他项抵消。灰色折线只连接测得的比值，缺口表示该轮未烧门禁。</p>
  </section>

  <section class="grid2" style="margin-top:14px">
    <div class="panel"><div class="chart-wrap">@@b1_chart@@</div>
      <p class="chart-note"><b>实线</b>=candidate（合入后）· <b>灰点</b>=当轮 baseline · 点色=当轮决策</p></div>
    <div class="panel"><div class="chart-wrap">@@b8_chart@@</div>
      <p class="chart-note"><b>实线</b>=candidate（合入后）· <b>灰点</b>=当轮 baseline · 点色=当轮决策</p></div>
  </section>

  <section class="grid2" style="margin-top:14px">
    <div class="panel"><div class="chart-wrap">@@prefill_chart@@</div>
      <p class="chart-note"><b>实线</b>=candidate · <b>灰点</b>=当轮 baseline · TTFT 越低越好</p></div>
    <div class="panel"><div class="chart-wrap">@@cumulative_chart@@</div></div>
  </section>

  <h2>逐项比值热力（全部 @@cycle_count@@ 轮）</h2>
  <section class="panel">
    <div class="head"><h3>B1 / B8 / prefill 的 candidate ÷ baseline</h3>
      <span class="hint">绿 ≥1.03 过门禁 · 黄 0.97–1.00 · 红 &lt;0.97</span></div>
    @@heatmap@@
  </section>

  <h2>周期时间轴</h2>
  <section class="panel">
    <div class="head"><h3>每轮 run_id 与 perf_index</h3><span class="hint">点击跳到明细行</span></div>
    @@timeline@@
  </section>

  <h2>版本性能产物（prerelease）</h2>
  <section class="panel">
    <div class="head"><h3>每次合入的版本快照</h3>
      <span class="hint">benchmarks/results/versions/&lt;version&gt;/ · 最新 @@latest_version@@ (@@latest_version_run@@)</span></div>
    @@versions@@
  </section>

  <h2>周期明细</h2>
  <section class="panel">
    <div class="head">
      <h3>全部轮次（含否决与未烧门禁）</h3>
      <div class="filters">
        <button class="active" data-filter="all">全部</button>
        <button data-filter="accepted">合入</button>
        <button data-filter="rejected">否决</button>
        <button data-filter="inconclusive">不确定</button>
      </div>
    </div>
    @@table@@
  </section>

  <footer class="page">
    <span>数据源：benchmarks/ledger/*.json（append-only）+ benchmarks/results/versions/*/manifest.json · 由 <code>python benchmarks/make_dashboard.py</code> 生成</span>
    <span>门禁：perf_index ≥ 1.03 · accuracy 12/12 · CV ≤ 8% · 单变量 · main 永不触碰</span>
  </footer>
</main>
<div id="tip"></div>
<script>__JS__</script>
</body>
</html>
"""

_PAGE = _PAGE.replace("__CSS__", _CSS).replace("__JS__", _JS)


if __name__ == "__main__":
    raise SystemExit(main())

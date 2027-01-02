"""Turn ``benchmarks/results`` into ``RESULTS.md`` + dependency-free SVG figures.

Hand-written SVG instead of matplotlib on purpose: the benchmark host may not
have plotting libraries, and the report must stay reproducible anywhere.
"""

from __future__ import annotations

import csv
import json
import math
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

RESULTS_DIR = REPO_ROOT / "benchmarks" / "results"
PALETTE = ["#2f6fb3", "#c8553d", "#2a9d8f", "#8a5cc4", "#e09f3e", "#4d7c0f"]

#: Bytes per parameter used for the roofline ceiling.
DTYPE_BYTES = {"float32": 4, "bfloat16": 2, "float16": 2}


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #

_NUMERIC_HINTS = ("_ms", "_s", "_p50", "_p99", "tok_s", "req_s", "util", "mb", "usage", "kv")


def _coerce(key: str, value: str):
    if value == "":
        return None
    try:
        return int(value)
    except ValueError:
        pass
    try:
        number = float(value)
    except ValueError:
        return value
    # ``float`` happily parses "nan"/"inf"/"-inf" and every downstream consumer
    # then lies: truthiness guards keep a NaN row, and ``max`` returns NaN only
    # when NaN happens to be *first*, so the published conclusion depends on row
    # order.  Refuse here, at the single point every cell passes through.
    if not math.isfinite(number):
        raise ValueError(f"{key}: non-finite value {value!r}")
    return number


def load_summary(path: Path = RESULTS_DIR / "summary.csv") -> list[dict]:
    """Read ``summary.csv`` into dicts, with numeric columns coerced."""
    if not path.exists():
        return []
    rows = []
    with path.open(newline="") as handle:
        for raw in csv.DictReader(handle):
            rows.append({key: _coerce(key, value) for key, value in raw.items()})
    return rows


def load_hw(path: Path = RESULTS_DIR / "hw.json") -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def load_env(path: Path = RESULTS_DIR / "env.json") -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


#: Files ``bench_cpu.py`` must have written before RESULTS.md may be published.
#: Every tier (``smoke``/``core``/``full``) begins with S0, which writes
#: ``hw.json``, and every run writes ``env.json`` before its first scenario, so a
#: missing file means the run was truncated or never probed the box — not that
#: the numbers are optional.  ``load_hw``/``load_env`` stay tolerant so the
#: render helper can still be unit-tested against partial dicts; the refusal
#: lives here, at the one place that publishes.
REQUIRED_PROVENANCE = ("hw.json", "env.json")


def missing_provenance(results: Path) -> list[str]:
    """Required harness files absent from ``results`` (empty list when ok)."""
    return [name for name in REQUIRED_PROVENANCE if not (results / name).is_file()]


def load_raw_dir(path: Path = RESULTS_DIR / "raw") -> list[dict]:
    """All per-step dicts from every raw run (used for the phase breakdown)."""
    steps: list[dict] = []
    for file in sorted(path.glob("*.jsonl")):
        for line in file.read_text().splitlines():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:  # pragma: no cover - truncated file
                continue
            if record.get("type") == "steps":
                steps.extend(record.get("steps") or [])
    return steps


# --------------------------------------------------------------------------- #
# SVG primitives
# --------------------------------------------------------------------------- #


def _esc(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _nice_ticks(low: float, high: float, count: int = 5) -> list[float]:
    if high <= low:
        high = low + 1.0
    raw = (high - low) / max(count - 1, 1)
    magnitude = 10 ** math.floor(math.log10(raw))
    for factor in (1, 2, 2.5, 5, 10):
        step = factor * magnitude
        if step >= raw:
            break
    start = math.floor(low / step) * step
    ticks = []
    value = start
    while value <= high + step * 0.001:
        if value >= low - step * 0.001:
            ticks.append(round(value, 6))
        value += step
        if len(ticks) > 12:  # pragma: no cover - defensive
            break
    return ticks


def _fmt_tick(value: float) -> str:
    if value == 0:
        return "0"
    if abs(value) >= 1000:
        return f"{value / 1000:g}k"
    if abs(value) >= 1:
        return f"{value:g}"
    return f"{value:.3g}"


def line_chart(
    series: list[dict],
    *,
    xlabel: str = "",
    ylabel: str = "",
    title: str = "",
    width: int = 620,
    height: int = 340,
    zero_y: bool = True,
) -> str:
    """Multi-series line chart.

    ``series`` is ``[{"name": str, "points": [(x, y), ...], "color": "#hex"?}, ...]``.
    Points with a ``None`` y are skipped (keeps gaps visible instead of lying).
    """
    pad_l, pad_r, pad_t, pad_b = 62, 16, 34, 44
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    usable = [
        (s["name"], s.get("color") or PALETTE[i % len(PALETTE)], [(x, y) for x, y in s["points"] if y is not None])
        for i, s in enumerate(series)
    ]
    xs = [x for _, _, pts in usable for x, _ in pts]
    ys = [y for _, _, pts in usable for _, y in pts]
    if not xs or not ys:
        return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"></svg>'

    x_lo, x_hi = min(xs), max(xs)
    if x_lo == x_hi:
        x_lo, x_hi = x_lo - 0.5, x_hi + 0.5
    y_lo = 0.0 if zero_y else min(ys)
    y_hi = max(ys) * 1.08 if max(ys) > 0 else 1.0

    def sx(x: float) -> float:
        return pad_l + (x - x_lo) / (x_hi - x_lo) * plot_w

    def sy(y: float) -> float:
        return pad_t + plot_h - (y - y_lo) / (y_hi - y_lo) * plot_h

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="-apple-system,Segoe UI,Roboto,sans-serif" font-size="11">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text x="{width / 2:.0f}" y="20" text-anchor="middle" font-size="13" '
        f'font-weight="600" fill="#1f2933">{_esc(title)}</text>',
    ]
    for tick in _nice_ticks(y_lo, y_hi, 5):
        y = sy(tick)
        parts.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" y2="{y:.1f}" '
            f'stroke="#e5e7eb" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" fill="#52606d">{_fmt_tick(tick)}</text>'
        )
    for tick in _nice_ticks(x_lo, x_hi, 5):
        x = sx(tick)
        parts.append(
            f'<text x="{x:.1f}" y="{pad_t + plot_h + 18}" text-anchor="middle" '
            f'fill="#52606d">{_fmt_tick(tick)}</text>'
        )
    parts.append(
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{pad_l + plot_w}" '
        f'y2="{pad_t + plot_h}" stroke="#9aa5b1" stroke-width="1"/>'
    )
    parts.append(
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + plot_h}" '
        f'stroke="#9aa5b1" stroke-width="1"/>'
    )

    for index, (name, color, points) in enumerate(usable):
        ordered = sorted(points)
        coords = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in ordered)
        parts.append(
            f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="2.2" '
            f'stroke-linejoin="round"/>'
        )
        for x, y in ordered:
            parts.append(f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="3" fill="{color}"/>')
        legend_y = pad_t + 6 + index * 16
        parts.append(
            f'<line x1="{pad_l + plot_w - 96}" y1="{legend_y}" x2="{pad_l + plot_w - 76}" '
            f'y2="{legend_y}" stroke="{color}" stroke-width="2.4"/>'
        )
        parts.append(
            f'<text x="{pad_l + plot_w - 70}" y="{legend_y + 4}" fill="#1f2933">{_esc(name)}</text>'
        )

    if ylabel:
        parts.append(
            f'<text x="16" y="{pad_t + plot_h / 2:.0f}" fill="#52606d" '
            f'transform="rotate(-90 16 {pad_t + plot_h / 2:.0f})" text-anchor="middle">{_esc(ylabel)}</text>'
        )
    if xlabel:
        parts.append(
            f'<text x="{pad_l + plot_w / 2:.0f}" y="{height - 6}" text-anchor="middle" '
            f'fill="#52606d">{_esc(xlabel)}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def bar_chart(
    labels: list[str],
    values: list[float | None],
    *,
    ylabel: str = "",
    title: str = "",
    width: int = 620,
    height: int = 320,
    colors: list[str] | None = None,
) -> str:
    """Vertical bar chart (used for the roofline comparison)."""
    pad_l, pad_r, pad_t, pad_b = 62, 16, 34, 56
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    valid = [v for v in values if v is not None]
    if not valid:
        return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"></svg>'
    y_hi = max(valid) * 1.1 or 1.0
    slot = plot_w / max(len(values), 1)
    bar_w = slot * 0.55

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="-apple-system,Segoe UI,Roboto,sans-serif" font-size="11">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text x="{width / 2:.0f}" y="20" text-anchor="middle" font-size="13" '
        f'font-weight="600" fill="#1f2933">{_esc(title)}</text>',
    ]
    for tick in _nice_ticks(0.0, y_hi, 5):
        y = pad_t + plot_h - tick / y_hi * plot_h
        parts.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l + plot_w}" y2="{y:.1f}" stroke="#e5e7eb"/>'
        )
        parts.append(
            f'<text x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" fill="#52606d">{_fmt_tick(tick)}</text>'
        )
    for index, (label, value) in enumerate(zip(labels, values)):
        if value is None:
            continue
        color = (colors or PALETTE)[index % len(colors or PALETTE)]
        x = pad_l + slot * index + (slot - bar_w) / 2
        bar_h = max(value / y_hi * plot_h, 0.5)
        y = pad_t + plot_h - bar_h
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" fill="{color}" rx="2"/>')
        parts.append(
            f'<text x="{x + bar_w / 2:.1f}" y="{y - 5:.1f}" text-anchor="middle" fill="#1f2933" '
            f'font-weight="600">{value:g}</text>'
        )
        parts.append(
            f'<text x="{x + bar_w / 2:.1f}" y="{pad_t + plot_h + 18}" text-anchor="middle" '
            f'fill="#52606d">{_esc(label)}</text>'
        )
    parts.append(
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{pad_l + plot_w}" y2="{pad_t + plot_h}" '
        f'stroke="#9aa5b1"/>'
    )
    if ylabel:
        parts.append(
            f'<text x="16" y="{pad_t + plot_h / 2:.0f}" fill="#52606d" '
            f'transform="rotate(-90 16 {pad_t + plot_h / 2:.0f})" text-anchor="middle">{_esc(ylabel)}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def bar_rows_chart(rows: list[tuple[str, float | None]], **kwargs) -> str:
    """Convenience wrapper: bar chart from ``[(label, value), ...]``."""
    return bar_chart([r[0] for r in rows], [r[1] for r in rows], **kwargs)


# --------------------------------------------------------------------------- #
# Roofline
# --------------------------------------------------------------------------- #


def roofline_bounds(
    hw: dict,
    params_est: int,
    *,
    dtype: str = "float32",
    kv_bytes_per_token: int = 0,
    context_len: int = 160,
    batch: int = 1,
) -> dict:
    """Theoretical ceilings for this machine, in tok/s (single stream by default).

    Decode is bandwidth bound: every step must read all weights once, plus the
    KV cache of every running request. Prefill is compute bound:
    ``flops = 2 * params * tokens``.
    """
    weight_bytes = params_est * DTYPE_BYTES.get(dtype, 4)
    read_gbs = float(hw.get("read_gbs") or 0.0)
    gflops = float(hw.get(f"matmul_gflops_{dtype}") or hw.get("matmul_gflops_fp32") or 0.0)
    decode_bytes = weight_bytes + batch * context_len * kv_bytes_per_token
    return {
        "weight_bytes": weight_bytes,
        "weight_gb": weight_bytes / 1e9,
        "decode_bytes_per_step": decode_bytes,
        "decode_tok_s": (read_gbs * 1e9 / decode_bytes * batch) if read_gbs and decode_bytes else None,
        "prefill_tok_s": (gflops * 1e9 / (2 * params_est)) if gflops and params_est else None,
        "read_gbs": read_gbs,
        "gflops": gflops,
    }


def utilization(measured: float | None, ceiling: float | None) -> float | None:
    if not measured or not ceiling:
        return None
    return round(measured / ceiling, 3)


def _decode_gb(bounds: dict) -> float:
    """Bytes one decode step must read, in GB -- the divisor of the ceiling.

    ``roofline_bounds`` divides by weights *plus* the KV read of
    ``context_len`` tokens (:341).  Quoting only ``weight_gb`` next to the
    resulting ceiling makes the printed formula disagree with the printed
    number (68.1 / 2.384 = 28.6 tok/s, while the real divisor 2.421 GB gives
    the published 28.1), so both sites that print the ceiling now print the
    divisor that produced it.
    """
    return bounds["decode_bytes_per_step"] / 1e9


def _kv_gb(bounds: dict) -> float:
    """The KV part of that divisor, in GB (0.0 when no KV term is used)."""
    return (bounds["decode_bytes_per_step"] - bounds["weight_bytes"]) / 1e9


# --------------------------------------------------------------------------- #
# Report
# --------------------------------------------------------------------------- #


def _num(value, digits: int = 1, dash: str = "—") -> str:
    return dash if value is None else f"{value:,.{digits}f}"


def _table(rows: list[dict], columns: list[tuple[str, str]]) -> str:
    head = "| " + " | ".join(name for name, _ in columns) + " |"
    sep = "| " + " | ".join("---" for _ in columns) + " |"
    body = []
    for row in rows:
        body.append("| " + " | ".join(_cell(row.get(key)) for _, key in columns) + " |")
    return "\n".join([head, sep, *body])


def _cell(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:,.2f}".rstrip("0").rstrip(".") if abs(value) < 10000 else f"{value:,.0f}"
    return str(value)


_SCENARIO_ID = re.compile(r"^(S\d+)")


def scenario_id(label) -> str:
    """``"S6on"`` -> ``"S6"``; unknown labels are returned unchanged."""
    match = _SCENARIO_ID.match(str(label or ""))
    return match.group(1) if match else str(label or "")


def _by(rows: list[dict], scenario: str) -> list[dict]:
    return [r for r in rows if scenario_id(r.get("scenario")) == scenario]


def _slo_goodput(rows: list[dict], itl_limit_ms: float = 50.0) -> list[dict]:
    """Rows whose ITL p99 still meets the interactive budget."""
    return [r for r in rows if r.get("itl_p99_ms") is not None and r["itl_p99_ms"] <= itl_limit_ms]


#: Under-delivery note for a recommendation whose numbers this run cannot back.
UNVERIFIED = "未验证：{reason}；本轮不把该结论当作实测发现"


def measured_findings(rows: list[dict], hw: dict | None = None, env: dict | None = None) -> dict[str, str]:
    """The recommendation-table symptoms, with every number read off *this* run.

    The first revision of the table hard-coded the numbers of one particular
    run ("MFU only single-digit percent", "32 threads 20-40% slower", "TTFT
    rises to 37 s", "L_in=2048 takes 4 s", "on/off differ by only 1%").  Those
    sentences stayed true only by coincidence: re-running on different hardware
    or with a tuned engine left the prose asserting measurements the fresh
    ledger contradicts, while ``prelease_publish.py --check`` compared bytes
    against an equally stale render and reported success.  Each symptom below
    is therefore *computed* from the rows being published; when the rows a
    sentence cites are absent the sentence degrades to an explicit
    :data:`UNVERIFIED` note instead of a fabricated measurement.
    """
    hw = hw or {}
    env = env or {}
    model = env.get("model") or {}
    params_est = int(model.get("params_est") or 0)
    fp32 = float(hw.get("matmul_gflops_fp32") or 0.0)
    ok = [r for r in rows if str(r.get("status")) == "ok"]
    found: dict[str, str] = {}

    def mfu_of(row_: dict):
        if not (params_est and fp32 and row_.get("out_tok_s")):
            return None
        return 2 * params_est * row_["out_tok_s"] / 1e9 / fp32

    # ---- R1: MFU / single-stream ITL ------------------------------------
    mfus = [
        m
        for m in (mfu_of(r) for r in ok if scenario_id(r.get("scenario")) in ("S2", "S8"))
        if m is not None
    ]
    itls = [
        r["itl_p50_ms"]
        for r in ok
        if (r.get("batch") or 0) == 1 and r.get("itl_p50_ms") is not None
    ]
    if mfus and itls:
        found["R1"] = (
            f"最忙配置 MFU 只有 **{max(mfus) * 100:.1f}%**、单流 ITL p50 为 "
            f"**{_num(min(itls), 0)} ms**（均为本轮实测），说明每步有大量与 batch 无关的固定开销"
        )
    else:
        found["R1"] = UNVERIFIED.format(reason="本轮缺少可算 MFU 的 S2/S8 吞吐行或单流 ITL")

    # ---- R2: 32-thread oversubscription ---------------------------------
    s1 = [r for r in ok if scenario_id(r.get("scenario")) == "S1" and r.get("out_tok_s")]
    slowdowns = []
    for batch in sorted({r.get("batch") for r in s1 if r.get("batch")}):
        wide = [r["out_tok_s"] for r in s1 if r.get("batch") == batch and r.get("threads") == 32]
        base = [r["out_tok_s"] for r in s1 if r.get("batch") == batch and r.get("threads") in (8, 16)]
        if wide and base and max(base) > 0:
            slowdowns.append(1.0 - wide[0] / max(base))
    util = [r["cpu_util"] for r in s1 if r.get("threads") == 32 and r.get("cpu_util") is not None]
    if slowdowns:
        worst = max(slowdowns)
        cpu = f"，CPU 利用率最高 {max(util):.2f}" if util else ""
        if worst >= 0:
            found["R2"] = f"32 线程比 8/16 线程慢 **{worst * 100:.0f}%**（S1 最差批，本轮实测{cpu}）"
        else:
            found["R2"] = (
                f"32 线程比 8/16 线程**不慢反快 {-worst * 100:.0f}%**（S1 最差批，本轮实测{cpu}），"
                "超订不是本轮瓶颈，R2 应降级"
            )
    else:
        found["R2"] = UNVERIFIED.format(reason="S1 缺少同批 T=32 与 T=8/16 的吞吐行")

    # ---- R3: KV capacity ceiling ----------------------------------------
    s8 = [r for r in ok if scenario_id(r.get("scenario")) == "S8" and r.get("out_tok_s")]
    full = sorted(
        (r for r in s8 if (r.get("kv_usage_peak") or 0.0) >= 0.99),
        key=lambda r: r.get("batch") or 0,
    )
    if full:
        first = full[0]
        tail = max(s8, key=lambda r: r.get("batch") or 0)
        peak_tok = max(r["out_tok_s"] for r in s8)
        kv_cap = (env.get("extra") or {}).get("kvcache") or {}
        blocks = f"在 {kv_cap['num_blocks']} 块 KV 下" if kv_cap.get("num_blocks") else ""
        drop = (
            f"，吞吐从 {_num(peak_tok, 0)} tok/s 掉到 {_num(tail['out_tok_s'], 0)} tok/s（抢占 + 重算）"
            if tail["out_tok_s"] < peak_tok
            else ""
        )
        found["R3"] = (
            f"S8 {blocks}并发 {first.get('batch')} 就把 KV 池打满（`kv_usage=1.0`），"
            f"并发 {tail.get('batch')} 时 TTFT 涨到 {_num((tail.get('ttft_p50_ms') or 0.0) / 1000.0, 1)} s"
            f"{drop}（本轮实测）"
        )
    else:
        found["R3"] = UNVERIFIED.format(reason="本轮 S8 没有 `kv_usage_peak` 打满的行")

    # ---- R5: prefill TTFT ------------------------------------------------
    s3 = [r for r in ok if scenario_id(r.get("scenario")) == "S3"]
    ttft = {r.get("prompt_len"): r.get("ttft_p50_ms") for r in s3 if r.get("ttft_p50_ms") is not None}
    long_ms, short_ms = ttft.get(2048), ttft.get(128)
    if long_ms is not None and short_ms is not None:
        found["R5"] = (
            f"prefill 的 TTFT 随输入长度上升（S3 本轮实测：L_in=128 → "
            f"{_num(short_ms / 1000.0, 2)} s，L_in=2048 → {_num(long_ms / 1000.0, 2)} s）"
        )
    else:
        found["R5"] = UNVERIFIED.format(reason="S3 缺少 L_in=128 与 L_in=2048 的 TTFT")
    return found


def render_report(
    rows: list[dict],
    *,
    hw: dict | None = None,
    env: dict | None = None,
    steps: list[dict] | None = None,
    itl_slo_ms: float = 50.0,
) -> str:
    """Build the markdown report. Tolerates missing scenarios (partial runs)."""
    hw = hw or {}
    env = env or {}
    steps = steps or []
    model = env.get("model") or {}
    params_est = model.get("params_est") or 0
    dtype = (rows[0].get("dtype") if rows else None) or "float32"
    num_layers = int(model.get("num_hidden_layers") or 0)
    kv_heads = int(model.get("num_key_value_heads") or 0)
    head_dim = int(
        model.get("head_dim")
        or (model.get("hidden_size") or 0) // max(model.get("num_attention_heads") or 1, 1)
    )
    kv_bytes_per_token = 2 * num_layers * kv_heads * head_dim * DTYPE_BYTES.get(dtype, 4)

    ok = [r for r in rows if str(r.get("status")) == "ok"]
    peak = max((r for r in ok if r.get("out_tok_s")), key=lambda r: r["out_tok_s"], default=None)
    bounds = roofline_bounds(
        hw, params_est, dtype=dtype, kv_bytes_per_token=kv_bytes_per_token, context_len=160, batch=1
    )
    single_ceiling = bounds["decode_tok_s"]
    # The batched ceiling depends on the batch and on how much KV each stream
    # must re-read, so it is computed from the peak row's own operating point.
    peak_bounds = None
    if peak:
        peak_bounds = roofline_bounds(
            hw,
            params_est,
            dtype=dtype,
            kv_bytes_per_token=kv_bytes_per_token,
            context_len=float(peak.get("prompt_len") or 0) + 0.6 * float(peak.get("output_len") or 0),
            batch=int(peak.get("batch") or 1),
        )
    single_stream = max(
        (r for r in ok if r.get("batch") == 1 and r.get("out_tok_s")),
        key=lambda r: r["out_tok_s"],
        default=None,
    )
    lines: list[str] = []
    add = lines.append
    section_no = [0]
    sub_no = [0]

    def section(title: str) -> int:
        """Numbered heading; keeps numbers contiguous for partial runs."""
        section_no[0] += 1
        sub_no[0] = 0
        add(f"## {section_no[0]}. {title}")
        return section_no[0]

    def subsection(title: str) -> None:
        sub_no[0] += 1
        add(f"### {section_no[0]}.{sub_no[0]} {title}")

    add("# mini-vllm CPU 压测结果")
    add("")
    add("> 由 `benchmarks/make_report.py` 从 `benchmarks/results/summary.csv` 自动生成。")
    add("> 判定标准见 [BENCHMARK.md](../BENCHMARK.md)；数字口径、预热与重复次数都以该文档为准。")
    add("")

    # ---------------------------------------------------------------- 结论
    section("结论摘要")
    add("")
    if peak:
        add(
            f"- **decode 吞吐上限（实测）**：`{_num(peak['out_tok_s'])} tok/s`"
            f"（{peak['scenario']} / B={peak['batch']} / L_in={peak['prompt_len']} / "
            f"T={peak['threads']}）"
        )
    if single_stream and single_ceiling:
        add(
            f"- **单流实测 vs roofline**：`{_num(single_stream['out_tok_s'])}` / "
            f"`{_num(single_ceiling)} tok/s`（{bounds['read_gbs']:g} GB/s ÷ "
            f"{_decode_gb(bounds):.2f} GB 每步读取 = {bounds['weight_gb']:.2f} GB 权重 + "
            f"{_kv_gb(bounds):.2f} GB KV），达到 **"
            f"{utilization(single_stream['out_tok_s'], single_ceiling) * 100:.0f}%**"
        )
    elif single_ceiling:
        add(
            f"- **单流 roofline 上界**：`{_num(single_ceiling)} tok/s`"
            f"（{bounds['read_gbs']:g} GB/s ÷ {_decode_gb(bounds):.2f} GB 每步读取 = "
            f"{bounds['weight_gb']:.2f} GB 权重 + {_kv_gb(bounds):.2f} GB KV）"
        )
    if peak and peak_bounds and peak_bounds["decode_tok_s"]:
        add(
            f"- **批量吞吐 vs 同工况上界**：`{_num(peak['out_tok_s'])}` / "
            f"`{_num(peak_bounds['decode_tok_s'])} tok/s` → **"
            f"{utilization(peak['out_tok_s'], peak_bounds['decode_tok_s']) * 100:.0f}%**"
            f"（B={peak['batch']}，每步读权重+KV 共 "
            f"{peak_bounds['decode_bytes_per_step'] / 1e9:.2f} GB）"
        )
    best_itl = [r for r in ok if r.get("batch") == 1 and r.get("itl_p50_ms")]
    if best_itl:
        # The bullet says 最快, so it must be the minimum of the rows it names,
        # not the first one in summary.csv order: the first row is an accident of
        # which scenarios ran and in what order, and reading it as the extreme
        # overstated the headline (62.37 ms vs the true 56.37 ms) on the very
        # page whose R1 detail derives min(itls) -- the artifact contradicted
        # itself.  min() over the same filtered list is order-invariant.
        fastest = min(best_itl, key=lambda r: r["itl_p50_ms"])
        # Name the row the number came from.  The bullet said 最快 but not 哪一行,
        # so the one value the page leads with had no cell a reader could check it
        # against: the S3 table (the scenario that wins) carried no ITL column,
        # and the fastest B=1 cell visible anywhere was S1/T16's 59.38 ms -- 5.1%
        # away from the headline.  The column is added above; this names the row.
        add(
            f"- **单流 ITL p50**：`{_num(fastest['itl_p50_ms'], 2)} ms`"
            f"（{fastest.get('scenario')} / L={fastest.get('prompt_len')} / "
            f"{fastest.get('threads')} 线程，每 token 最快）"
        )
    s6_on = next((r for r in ok if str(r.get("scenario")) == "S6on"), None)
    s6_off = next((r for r in ok if str(r.get("scenario")) == "S6off"), None)
    if s6_on and s6_off and s6_on.get("ttft_p50_ms") and s6_off.get("ttft_p50_ms"):
        add(
            f"- **前缀缓存收益**：共享前缀的 TTFT "
            f"`{_num(s6_off['ttft_p50_ms'], 0)}` → `{_num(s6_on['ttft_p50_ms'], 0)} ms`"
            f"（{s6_off['ttft_p50_ms'] / s6_on['ttft_p50_ms']:.1f}×），"
            f"KV 峰值 {_cell(s6_off.get('kv_usage_peak'))} → {_cell(s6_on.get('kv_usage_peak'))}"
        )
    ttfts = [r for r in ok if r.get("scenario") == "S3"]
    if ttfts:
        worst = max(ttfts, key=lambda r: r.get("prompt_len") or 0)
        add(
            f"- **最长 prompt 的 TTFT**：L_in={worst['prompt_len']} → "
            f"`{_num(worst['ttft_p50_ms'], 1)} ms`"
        )
    add("")

    # ---------------------------------------------------------------- 环境
    section("环境与复现")
    add("")
    if env:
        add(f"- CPU：{env.get('cpu_model')} / {env.get('cpus', {}).get('physical')} 物理核"
            f"（{env.get('cpus', {}).get('logical')} 逻辑核）")
        add(f"- torch {env.get('torch')} / transformers {env.get('transformers')} / "
            f"Python {env.get('python')} / kernel {env.get('kernel')}")
        add(f"- 线程：torch intra-op={env.get('threads', {}).get('torch')}，"
            f"inter-op={env.get('threads', {}).get('interop')}, "
            f"OMP={env.get('threads', {}).get('OMP_NUM_THREADS') or '未设置'}")
        add(f"- 模型：{env.get('model', {}).get('path')}（{params_est / 1e6:.0f}M 参数估算），"
            f"dtype={dtype}")
        commit = env.get("git_commit")
        add(
            f"- 代码版本：`{commit}` @ {env.get('timestamp')}"
            if commit and commit != "unknown"
            else f"- 代码版本：非 git 工作副本 @ {env.get('timestamp')}"
        )
    add("")
    add("```bash")
    add("python benchmarks/bench_cpu.py --scenario core --model <模型目录> --fresh")
    add("python benchmarks/make_report.py")
    add("```")
    add("")

    # ---------------------------------------------------------------- 硬件
    section("硬件探针与 roofline")
    add("")
    if hw:
        add(f"| 指标 | 实测 |\n| --- | --- |")
        add(f"| 内存拷贝带宽 | {hw.get('memcpy_gbs', '—')} GB/s |")
        add(f"| 内存读带宽 | {hw.get('read_gbs', '—')} GB/s |")
        fp32_size = hw.get("matmul_size_fp32")
        bf16_size = hw.get("matmul_size_bf16")
        add(f"| fp32 GEMM | {hw.get('matmul_gflops_fp32', '—')} GFLOPS |")
        add(f"| bf16 GEMM | {hw.get('matmul_gflops_bf16', '—')} GFLOPS"
            + (f"（{bf16_size}² 矩阵，bf16 太慢放不下 2048²）" if bf16_size and bf16_size != fp32_size else "")
            + " |")
        add("")
        noise = hw.get("gemm_noise")
        if noise and float(noise) > 1.15:
            add(
                f"> 采样噪声：fp32 GEMM 的 max/min 为 **{float(noise):.2f}×**，说明压测期间机器上还有别的负载。"
                "roofline 分母取**最强样本**（即上界取最宽松值），所以下文的利用率百分比是**保守**的。"
            )
            add("")
        bf16 = float(hw.get("matmul_gflops_bf16") or 0.0)
        fp32 = float(hw.get("matmul_gflops_fp32") or 0.0)
        if fp32 and bf16 and bf16 < fp32 * 0.25:
            add(
                f"> 注意：bf16 GEMM 只有 fp32 的 {bf16 / fp32 * 100:.2f}%——这颗 CPU 没有原生 BF16 指令，"
                "torch 走的是 fp32 模拟路径。所以在本机上 **bf16 权重不会更快**，"
                "压测与调优都用 fp32；bf16 只用于核对权重加载和显存占用。"
            )
            add("")
        add(
            f"按每步读取 {_decode_gb(bounds):.2f} GB（{bounds['weight_gb']:.2f} GB 权重 + "
            f"{_kv_gb(bounds):.2f} GB 的 KV 读取）、{bounds['read_gbs']:g} GB/s 读带宽估算，"
            f"单流 decode 的理论上界约 **{_num(single_ceiling)} tok/s**"
            f"（prefill 上界约 {_num(bounds['prefill_tok_s'], 0)} tok/s）。"
            f"每 token KV 读取约 {kv_bytes_per_token / 1024:.0f} KB。"
        )
        add("")
    else:
        add("_未采集硬件探针数据（S0 未运行）。_")
        add("")

    # ---------------------------------------------------------------- S1
    s1 = _by(rows, "S1")
    if s1:
        section("S1 线程数扫描")
        add("")
        add(_table(s1, [("线程", "threads"), ("批", "batch"), ("TTFT p50 (ms)", "ttft_p50_ms"),
                        ("ITL p50 (ms)", "itl_p50_ms"), ("输出 tok/s", "out_tok_s"),
                        ("CPU 利用率", "cpu_util")]))
        add("")
        for batch in sorted({r.get("batch") for r in s1 if r.get("batch")}):
            group = [r for r in s1 if r.get("batch") == batch]
            best = max((r for r in group if r.get("out_tok_s")), key=lambda r: r["out_tok_s"], default=None)
            if best:
                add(f"- B={batch}：最优线程数 **{best['threads']}**（{_num(best['out_tok_s'])} tok/s）")
        add("")
        add("![线程数扫描](figs/s1_threads.svg)")
        add("")

    # ---------------------------------------------------------------- S2
    s2 = _by(rows, "S2")
    if s2:
        section("S2 批大小扫描（decode 吞吐）")
        add("")
        add(_table(s2, [("批", "batch"), ("TTFT p50 (ms)", "ttft_p50_ms"), ("ITL p50 (ms)", "itl_p50_ms"),
                        ("ITL p99 (ms)", "itl_p99_ms"), ("TPOT p50 (ms)", "tpot_p50_ms"),
                        ("输出 tok/s", "out_tok_s"), ("总 tok/s", "total_tok_s"),
                        ("CPU", "cpu_util"), ("KV", "kv_usage_peak")]))
        add("")
        add("![批大小扫描](figs/s2_batch.svg)")
        add("")

    # ---------------------------------------------------------------- S3
    s3 = _by(rows, "S3")
    if s3:
        section("S3 输入长度扫描（prefill）")
        add("")
        add(_table(s3, [("L_in", "prompt_len"), ("TTFT p50 (ms)", "ttft_p50_ms"),
                        ("ITL p50 (ms)", "itl_p50_ms"), ("E2E p50 (ms)", "e2e_p50_ms"),
                        ("总 tok/s", "total_tok_s"), ("输出 tok/s", "out_tok_s")]))
        add("")
        add("![输入长度扫描](figs/s3_prompt.svg)")
        add("")

    # ---------------------------------------------------------------- S8
    s8 = _by(rows, "S8")
    if s8:
        section("S8 容量上限")
        add("")
        add(_table(s8, [("并发", "batch"), ("TTFT p50 (ms)", "ttft_p50_ms"),
                        ("输出 tok/s", "out_tok_s"), ("KV 峰值", "kv_usage_peak"),
                        ("抢占", "preemptions"), ("状态", "status")]))
        add("")
        saturated = [r for r in s8 if (r.get("kv_usage_peak") or 0) >= 0.99]
        if saturated:
            first = min(saturated, key=lambda r: r.get("batch") or 0)
            add(
                f"- KV 池在**并发 {first['batch']}** 就被打满（`kv_usage_peak` = 1.0），"
                f"之后靠抢占腾位，TTFT 从 {_num(s8[0].get('ttft_p50_ms'), 0)} ms 涨到 "
                f"{_num(max(r.get('ttft_p50_ms') or 0 for r in s8), 0)} ms。"
            )
            kv_cap = (env.get("extra") or {}).get("kvcache") or {}
            if kv_cap.get("tokens_capacity"):
                add(
                    f"- 本次固定 `num_kvcache_blocks={kv_cap.get('num_blocks')}` × "
                    f"`block_size={kv_cap.get('block_size')}` = "
                    f"**{kv_cap['tokens_capacity']} token** 的池子，"
                    f"而 B={first['batch']} × L_in={first.get('prompt_len')} 就要 "
                    f"{(first['batch'] or 0) * (first.get('prompt_len') or 0)} token。"
                    "所以这条曲线量的是**内存容量**，不是算力。"
                )
        add("")

    # ---------------------------------------------------------------- S9
    s9 = _by(rows, "S9")
    if s9:
        section("S9 服务层（含 HTTP/SSE/反解开销）")
        add("")
        add(_table(s9, [("并发", "batch"), ("E2E p50 (ms)", "e2e_p50_ms"),
                        ("E2E p99 (ms)", "e2e_p99_ms"), ("输出 tok/s", "out_tok_s")]))
        add("")
        if s2:
            l1 = {r.get("batch"): r for r in s2}
            for row in s9:
                base = l1.get(row.get("batch"))
                if base and base.get("out_tok_s") and row.get("out_tok_s"):
                    add(
                        f"- C={row['batch']}：L2/L1 吞吐比 = "
                        f"`{row['out_tok_s'] / base['out_tok_s']:.2f}`"
                        f"（{_num(row['out_tok_s'])} vs {_num(base['out_tok_s'])} tok/s）"
                    )
            add("")

    # ---------------------------------------------------------------- 其他
    extras = [(name, _by(rows, name)) for name in ("S4", "S5", "S6", "S7")]
    extras = [(name, group) for name, group in extras if group]
    if extras:
        section("其他场景")
        add("")
        for name, group in extras:
            add(f"### {name}")
            add("")
            add(_table(group, [("场景", "scenario"), ("批", "batch"), ("L_in", "prompt_len"),
                               ("out", "output_len"), ("dtype", "dtype"),
                               ("TTFT p50 (ms)", "ttft_p50_ms"), ("ITL p50 (ms)", "itl_p50_ms"),
                               ("输出 tok/s", "out_tok_s")]))
            add("")

    # ---------------------------------------------------------------- 分层
    if steps:
        prefill = [s for s in steps if s.get("is_prefill")]
        decode = [s for s in steps if not s.get("is_prefill")]

        def total(items, key):
            return sum(float(s.get(key) or 0.0) for s in items)

        # S10 is defined in BENCHMARK.md as "reuse the steps S2 wrote to disk", but
        # load_raw_dir pools every ``{"type":"steps"}`` record from raw/*.jsonl, i.e.
        # S1/S2/S3/S6/S8 alike -- the published table counts 40 prefill + 1,146
        # decode steps, which is far more than S2 (5 points x 16 tokens = 80 decode
        # steps) can produce.  Name the real scope in the label instead of implying
        # the table is an S2-only view; the counts themselves are printed below.
        section("分层耗时（S10：每 step 拆解，数据来自 raw/ 全部 run 的 steps）")
        add("")
        # The header must describe the cells the loop actually writes: columns 2-3 are
        # shared-of-step-time percentages and 4-5 are the accumulated milliseconds, so
        # the step counts belong in the label, not in a column of their own.
        add("| 阶段 | prefill 占比 | decode 占比 | prefill 耗时 | decode 耗时 |")
        add("| --- | --- | --- | --- | --- |")
        for key, label in (("schedule_ms", "调度 schedule"), ("forward_ms", "前向 forward"),
                           ("postprocess_ms", "后处理 postprocess")):
            pf, de = total(prefill, key), total(decode, key)
            pf_all, de_all = total(prefill, "step_ms"), total(decode, "step_ms")
            add(
                f"| {label} | {pf / pf_all * 100 if pf_all else 0:.1f}% | "
                f"{de / de_all * 100 if de_all else 0:.1f}% | "
                f"{_num(pf, 0)} ms | {_num(de, 0)} ms |"
            )
        add(f"| **合计（{len(prefill)} / {len(decode)} 步）** | 100.0% | 100.0% | "
            f"{_num(total(prefill, 'step_ms'), 0)} ms | {_num(total(decode, 'step_ms'), 0)} ms |")
        add("")

    # ---------------------------------------------------------------- SLO
    if ok and any(r.get("itl_p99_ms") for r in ok):
        good = _slo_goodput(ok, itl_slo_ms)
        section(f"SLO 视角（ITL p99 ≤ {itl_slo_ms:g} ms）")
        add("")
        if good:
            best = max((r for r in good if r.get("out_tok_s")), key=lambda r: r["out_tok_s"], default=None)
            if best:
                add(
                    f"- 仍然满足交互体验的最大吞吐：`{_num(best['out_tok_s'])} tok/s`"
                    f"（{best['scenario']} / B={best['batch']} / ITL p99={_num(best['itl_p99_ms'], 1)} ms）"
                )
            add(f"- 达标配置数：{len(good)} / {len(ok)}")
        else:
            add(f"- **没有任何配置**达到 ITL p99 ≤ {itl_slo_ms:g} ms——纯 CPU 下的交互体验上限就到这里。")
        add("")

    # ---------------------------------------------------------------- 瓶颈
    section("瓶颈定位与优化建议（本轮只测不改）")
    add("")
    mfu_rows = []
    peak_gflops = float(hw.get("matmul_gflops_fp32") or 0.0) or None
    for row_ in ok:
        # Useful FLOPs actually delivered: one forward pass of the whole model per
        # emitted token, using the *measured* throughput (so preemption thrash and
        # queueing show up as lost efficiency instead of being averaged away).
        if row_.get("out_tok_s") and scenario_id(row_.get("scenario")) in ("S2", "S8"):
            mfu_rows.append((row_, 2 * params_est * row_["out_tok_s"] / 1e9))
    if mfu_rows and peak_gflops:
        subsection("算力利用率（MFU = 2·params·tok/s ÷ 峰值 GEMM）")
        add("")
        add("| 场景 | B | 实测 tok/s | 有效 GFLOPS | 峰值 GFLOPS | MFU |")
        add("| --- | --- | --- | --- | --- | --- |")
        for row_, gflops in sorted(mfu_rows, key=lambda item: item[0].get("batch") or 0):
            add(
                f"| {row_.get('scenario')} | {row_.get('batch')} | {_num(row_['out_tok_s'], 2)} | "
                f"{gflops:,.0f} | {peak_gflops:,.0f} | {gflops / peak_gflops * 100:.1f}% |"
            )
        add("")
        best_mfu = max(gflops / peak_gflops for _, gflops in mfu_rows)
        if best_mfu < 0.25:
            add(
                f"最忙的配置也只用到峰值算力的 **{best_mfu * 100:.1f}%**，"
                "说明瓶颈不在 GEMM，而在 GEMM 之外的逐层开销"
                "（KV 拼接、多次小 kernel、Python 循环）。"
            )
        else:
            add(
                f"最忙的配置已经用到峰值算力的 **{best_mfu * 100:.1f}%**，"
                "GEMM 本身接近打满；此时再想提速只能减少「每 token 要做的 GEMM 次数」"
                "（融合算子、量化、投机解码），堆线程没有意义。"
            )
        add("")

    s1_rows = [r for r in ok if scenario_id(r.get("scenario")) == "S1" and r.get("out_tok_s")]
    s1_batches = sorted({r.get("batch") for r in s1_rows if r.get("batch")})
    if len({r.get("threads") for r in s1_rows}) >= 2 and s1_batches:
        subsection("线程扩展效率（E_T = 吞吐_T ÷ (T / T_min · 吞吐_T_min)，1.0 为线性扩展）")
        add("")
        header = "| 线程 | " + " | ".join(f"B={b} tok/s | B={b} E_T" for b in s1_batches) + " |"
        add(header)
        add("| --- " * (1 + 2 * len(s1_batches)) + "|")
        for threads in sorted({r.get("threads") for r in s1_rows}):
            cells = [str(threads)]
            for batch in s1_batches:
                group = [r for r in s1_rows if r.get("threads") == threads and r.get("batch") == batch]
                current = group[0] if group else None
                base = min(
                    (r for r in s1_rows if r.get("batch") == batch),
                    key=lambda r: r.get("threads") or 0,
                    default=None,
                )
                if not current or not base:
                    cells += ["—", "—"]
                    continue
                if base is current:
                    efficiency = 1.0
                else:
                    scale = current["threads"] / base["threads"]
                    efficiency = current["out_tok_s"] / (scale * base["out_tok_s"])
                cells += [_num(current["out_tok_s"]), f"{efficiency:.2f}"]
            add("| " + " | ".join(cells) + " |")
        add("")

    subsection("建议清单（按 收益 ÷ 改动成本 排序）")
    add("")

    def _pick(scenario: str, batch=None):
        for candidate in ok:
            if str(candidate.get("scenario")) == scenario and (
                batch is None or candidate.get("batch") == batch
            ):
                return candidate
        return None

    s6_on, s6_off = _pick("S6on"), _pick("S6off")
    if s6_on and s6_off and s6_on.get("ttft_p50_ms") and s6_off.get("ttft_p50_ms"):
        speedup = s6_off["ttft_p50_ms"] / s6_on["ttft_p50_ms"]
        r4_evidence = (
            f"S6 证实前缀缓存有效：TTFT {_num(s6_off['ttft_p50_ms'], 0)} → "
            f"{_num(s6_on['ttft_p50_ms'], 0)} ms（{speedup:.1f}×），"
            f"KV 占用 {_cell(s6_off.get('kv_usage_peak'))} → {_cell(s6_on.get('kv_usage_peak'))}。"
            "但命中前提是「该前缀已经 prefill 过」——同一批里 4 个完全相同的 prompt "
            "同时调度时命中率为 0（未验证：本轮没有同批重复 prompt 的 on/off 对照，"
            f"上面的 {speedup:.1f}× 是预热后的），因为谁都没先算完"
        )
        r4_action = (
            "批内前缀共享：同一 prefill step 里相同前缀的请求只算一次，其余等待/挂靠；"
            "或对 shared-prefix 场景（system prompt）做预填缓存预热接口"
        )
        r4_gain = f"同批共享前缀场景 TTFT 再降 2×+（对比当前 {_num(s6_on.get('ttft_p50_ms'), 0)} ms）"
    else:
        r4_evidence = "S6 未运行或缺少 TTFT 数据"
        r4_action = "补跑 S6 后再评估前缀缓存的收益"
        r4_gain = "待测"

    symptoms = measured_findings(ok, hw, env)
    rows_rec = [
        (
            "R1",
            symptoms["R1"],
            "重写 `_naive_decode`：把每层、每请求的 `_gather_cached` 合成一次 `index_select`，"
            "或直接按 block 视图构造 SDPA 的 mask，不再物理拼接 KV",
            "decode 2–4×（预期最大的一笔）",
            "重跑 S2/S3，看 ITL p50 与 out_tok_s；并核对与 transformers 的逐 token 一致性测试仍然通过",
        ),
        (
            "R2",
            symptoms["R2"],
            "默认线程数按物理核（16）而不是逻辑核（32）设置，并在 README/CLI 帮助里写明",
            "1.2–1.4×（免超订）",
            "重跑 S1，比较 T=8/16/32 的 out_tok_s",
        ),
        (
            "R3",
            symptoms["R3"],
            "`num_kvcache_blocks` 按可用内存自动推导，启动日志打印 token 容量；"
            "抢占时优先换出而不是整段重算",
            # Arithmetic, not a guess: one KV token is 2 * 28 layers * 8 kv heads *
            # 128 head_dim * 4 B = 229,376 B, a 32-token block is 7,340,032 B = 7.34 MB,
            # and the S8 pool the sentence describes is 128 blocks = 0.94 GB.  Going 4x
            # means three more pools, i.e. 3 * 0.94 = 2.82 GB extra (3.76 GB total) --
            # the old "~3.5 GB" was neither the total nor the increment.
            "消除抢占抖动；容量翻 4× 只需多 ~2.8 GB 内存"
            "（每 32 token 块 7.34 MB，128 块 ≈ 0.94 GB，再买 3 池 = 2.82 GB）",
            "重跑 S8，看 preemptions 是否归零、out_tok_s 是否单调上升",
        ),
        ("R4", r4_evidence, r4_action, r4_gain, "重跑 S6，比较 S6on/S6off 的 ttft_p50_ms 与 kv_usage"),
        (
            "R5",
            symptoms["R5"],
            "prefill 复用 decode 的 block 视图，去掉逐层 gather；长 prompt 下开 `torch.compile`"
            "（CPU 上只编译线性层与 SDPA）",
            "prefill 1.5–2×",
            "重跑 S3，看 ttft_p50_ms 与 total_tok_s",
        ),
    ]
    add("| # | 现象（本报告实测） | 改动 | 预期收益 | 怎么验证 |")
    add("| --- | --- | --- | --- | --- |")
    for tag, symptom, action, gain, check in rows_rec:
        add(f"| {tag} | {symptom} | {action} | {gain} | {check} |")
    add("")

    add(
        "> 本轮按约定**只测不改**：以上每条都给出可复现的验证命令，改动放到下一轮，"
        "避免「边改边测」导致基线漂移。"
    )
    add("")

    section("说明与偏差")
    add("")
    add("- 所有延迟含排队时间；`prefill` 字段是各 step 前向耗时累加，不是估算。")
    add("- `out_tok_s` 用 `Σ生成 token / 墙钟`，输出长度由 `ignore_eos + greedy` 固定。")
    add("- CPU 利用率以「占满全部逻辑核 = 1.0」为口径，32 线程超订时会 >1.0 的瞬时值不会出现，"
        "因为分母是逻辑核数。")
    add("- 未做多次跨进程重复；同机其它负载会影响离散度，报告中位数。")
    add("- 每点重复次数见 `env.json` 的 `extra.reps`（core 档 2 次，取中位数）；"
        "S6/S7 是 1 次，因为比较的是同机两组配置的比值。")
    if s6_on and s6_off and s6_on.get("ttft_p50_ms") and s6_off.get("ttft_p50_ms"):
        speedup = s6_off["ttft_p50_ms"] / s6_on["ttft_p50_ms"]
        s6_note = (
            "否则同批 4 个相同 prompt 谁都没先算完，前缀缓存必然全是 miss——"
            f"本轮 S6（预热后）on/off TTFT 为 {speedup:.1f}×；"
            "同批重复 prompt 的命中率本轮未验证。"
        )
    else:
        s6_note = (
            "否则同批 4 个相同 prompt 谁都没先算完，前缀缓存必然全是 miss"
            "（未验证：本轮缺 S6on/S6off 的 TTFT）。"
        )
    add("- S6 在测量前先跑一个**完整的同前缀请求**（预热计入 setup，不计入指标），" + s6_note)
    add("- `core` 档不含 S4（输出长度）、S5（dtype）、S7（chunk 预算）：S5 在本机会因为"
        "无原生 BF16 而退化成衡量模拟层，已改为自动跳过；S4/S7 需要 `full` 档。")
    add("- 本机为单 socket 单 NUMA，没有跨 NUMA 访存；换双路机器数字不可直接比。")
    add("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Figures
# --------------------------------------------------------------------------- #


def build_figures(rows: list[dict], figs_dir: Path) -> list[Path]:
    """Write every available figure; returns the files actually created."""
    figs_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    def save(name: str, svg: str) -> None:
        path = figs_dir / name
        path.write_text(svg)
        written.append(path)

    s1 = _by(rows, "S1")
    if s1:
        series = []
        for batch in sorted({r.get("batch") for r in s1 if r.get("batch")}):
            points = sorted((r["threads"], r.get("out_tok_s")) for r in s1 if r.get("batch") == batch)
            series.append({"name": f"B={batch}", "points": points})
        save("s1_threads.svg", line_chart(series, xlabel="torch 线程数", ylabel="输出 tok/s",
                                         title="线程数 vs decode 吞吐"))

    s2 = _by(rows, "S2")
    if s2:
        ordered = sorted(s2, key=lambda r: r.get("batch") or 0)
        save(
            "s2_batch.svg",
            line_chart(
                [
                    {"name": "输出 tok/s", "points": [(r["batch"], r.get("out_tok_s")) for r in ordered]},
                    {"name": "ITL p50 (ms)", "points": [(r["batch"], r.get("itl_p50_ms")) for r in ordered]},
                ],
                xlabel="批大小", ylabel="tok/s  /  ms", title="批大小 vs 吞吐与 ITL",
            ),
        )

    s3 = _by(rows, "S3")
    if s3:
        ordered = sorted(s3, key=lambda r: r.get("prompt_len") or 0)
        save(
            "s3_prompt.svg",
            line_chart(
                [{"name": "TTFT p50 (ms)", "points": [(r["prompt_len"], r.get("ttft_p50_ms")) for r in ordered]}],
                xlabel="prompt token 数", ylabel="TTFT (ms)", title="输入长度 vs 首 token 延迟",
            ),
        )

    return written


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="build RESULTS.md from benchmark results")
    parser.add_argument("--results", default=str(RESULTS_DIR))
    args = parser.parse_args(argv)

    results = Path(args.results)
    try:
        rows = load_summary(results / "summary.csv")
    except ValueError as exc:
        # Fail closed *before* build_figures(): a refused run must leave the
        # previous RESULTS.md/figs untouched rather than half-rewritten.
        raise SystemExit(f"refusing to build {results}: {exc}") from None
    if not rows:
        raise SystemExit(f"no results found at {results / 'summary.csv'}; run bench_cpu.py first")
    # Refuse *before* build_figures() and before RESULTS.md is opened, so a
    # refused run leaves the previous report and figs byte-identical.  Passing
    # an empty dict through instead is what used to publish a report that
    # asserted the hardware probe never ran (hw.json missing) or that the model
    # weighs "0.00 GB" at "0.0%" MFU (env.json missing) — both as facts, exit 0.
    missing = missing_provenance(results)
    if missing:
        raise SystemExit(
            f"refusing to build {results}: missing {', '.join(missing)}. "
            "Every tier of bench_cpu.py starts with S0, so these describe the run, "
            "not optional decoration: without hw.json the roofline table and the "
            "whole MFU section vanish while the report claims the probe never ran; "
            "without env.json the model geometry is empty and the report prints "
            "'0.00 GB' weights, '0 KB' KV per token and 0.0% MFU as measurements. "
            "Re-run bench_cpu.py (smoke/core/full all regenerate both files)."
        )
    hw = load_hw(results / "hw.json")
    env = load_env(results / "env.json")
    steps = load_raw_dir(results / "raw")
    figures = build_figures(rows, results / "figs")
    report = render_report(rows, hw=hw, env=env, steps=steps)
    path = results / "RESULTS.md"
    path.write_text(report)
    print(f"wrote {path} ({len(rows)} rows, {len(figures)} figures)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Tests for the performance dashboard and the version snapshot pipeline.

These run against the real, committed evidence under ``benchmarks/ledger`` and
``benchmarks/results/versions``: the dashboard is only trustworthy if it can
render the repository's actual history, so a synthetic fixture would test the
wrong thing.  Anything that writes goes to ``tmp_path``.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks import make_dashboard as dash  # noqa: E402
from scripts import version_snapshot as snap  # noqa: E402


# --------------------------------------------------------------------------- #
# cycles / model
# --------------------------------------------------------------------------- #


def test_load_cycles_is_chronological_and_complete():
    cycles = dash.load_cycles()
    assert cycles, "ledger is empty"
    assert [c["n"] for c in cycles] == list(range(1, len(cycles) + 1))
    stamps = [c["created_at"] for c in cycles]
    assert stamps == sorted(stamps), "cycles must be ordered by created_at"
    for cycle in cycles:
        assert set(cycle["cases"]) == set(dash.CASES)
        assert cycle["decision"] in {"accepted", "rejected", "inconclusive", "timeout", "skipped"}


def test_cumulative_only_grows_on_accepted():
    cycles = dash.load_cycles()
    running = 1.0
    for cycle in cycles:
        # non-circular: the flag must equal the re-derived verdict, not itself
        derived = dash.accepted_cycle(cycle)
        assert cycle["accepted"] is derived, f"cycle {cycle['n']}: accepted must be derived"
        if derived:
            running *= cycle["perf_index"]
        assert cycle["cumulative"] == pytest.approx(running, rel=1e-9)


def test_case_ratios_match_their_metrics():
    for cycle in dash.load_cycles():
        for case, (_, kind) in dash.CASES.items():
            record = cycle["cases"][case]
            baseline, candidate, ratio = record["baseline"], record["candidate"], record["ratio"]
            if baseline is None or candidate is None or ratio is None:
                continue
            expected = baseline / candidate if kind == "ttft" else candidate / baseline
            assert ratio == pytest.approx(expected, rel=1e-6), f"cycle {cycle['n']} {case}"


def test_failed_cycles_are_kept_not_filtered():
    cycles = dash.load_cycles()
    assert any(c["decision"] == "rejected" for c in cycles), "rejected cycles must stay visible"
    assert any(c["perf_index"] is None for c in cycles), "unmeasured cycles must stay visible"


# --------------------------------------------------------------------------- #
# rendering
# --------------------------------------------------------------------------- #


def test_render_html_contains_every_section():
    cycles = dash.load_cycles()
    versions = dash.load_versions()
    html = dash.render_html(dash.build_model(cycles, versions, dash.git_meta()))

    for needle in (
        "性能优化曲线",
        "逐项比值热力",
        "周期时间轴",
        "版本性能产物",
        "周期明细",
        "perf_index",
    ):
        assert needle in html, f"missing section: {needle}"
        # no unfilled template placeholders survived
    assert "@@" not in html.split("<script")[0], "unfilled @@placeholder@@ left in markup"
    assert "<svg" in html
    assert "http://" not in html.replace("http://www.w3.org", ""), "no external assets"


def _without_prose(html: str) -> str:
    """Drop the free-form ledger reason column, which may legitimately say NaN.

    The guarantee under test is that no CHART emits a non-finite number. The
    per-cycle reason is quoted verbatim from ``benchmarks/ledger``, so a cycle
    that fixed a NaN bug would otherwise turn this test red just for describing
    it ("rows left uninitialized (NaN downstream)").
    """
    html = re.sub(r'title="[^"]*"', 'title=""', html)
    html = re.sub(r'<td class="reason".*?</td>', "", html, flags=re.S)
    # The prerelease KPI quotes the tip commit SUBJECT (make_dashboard.py:922
    # renders ``head_subject[:46]``), which is free-form git prose just like the
    # reason column -- and a commit that describes a NaN fix ("stop the dashboard
    # NaN guard from flagging ordinary prose") would otherwise turn this test red
    # for the cycle that landed it, and for every cycle after it.
    return re.sub(
        r'<div class="kpi"><div class="kpi-label">当前 prerelease</div>.*?</div></div>',
        "",
        html,
        flags=re.S,
    )


def test_charts_never_produce_nan():
    html = dash.render_html(dash.build_model(dash.load_cycles(), [], dash.git_meta()))
    markup = _without_prose(html)
    assert "NaN" not in markup
    # Non-finite numbers, not the letters: matching the bare substring "nan"
    # would flag ordinary prose such as "finance" or "governance", which made
    # this test fail whenever a cycle's subject happened to contain one.
    assert not re.search(r"(?<![a-z])nan(?![a-z])", markup.lower())
    # The prose really is the only place a NaN can hide, so prove the stripper
    # still leaves the charts themselves in the document.
    assert "<svg" in markup and "perf_index" in markup


@pytest.mark.parametrize("low,high", [(0.86, 1.35), (1320, 1420), (30, 62), (0.0, 2.02)])
def test_ticks_are_dense_and_stable(low, high):
    ticks = dash._ticks(low, high)
    assert len(ticks) >= 4, "ratio axes need enough gridlines to read a 3% gate"
    steps = [b - a for a, b in zip(ticks, ticks[1:])]
    assert len(set(round(s, 12) for s in steps)) == 1, "tick step must be uniform"
    assert all(low <= t <= high for t in ticks), "ticks stay inside the domain"


def test_axis_domain_covers_all_cycles():
    cycles = dash.load_cycles()
    model = dash.build_model(cycles, [], dash.git_meta())
    assert max(c["n"] for c in cycles) == len(cycles)
    assert model["summary"]["cycles"] == len(cycles)


# --------------------------------------------------------------------------- #
# writing
# --------------------------------------------------------------------------- #


def test_write_dashboard_emits_html_and_json(tmp_path):
    result = dash.write_dashboard(out_dir=tmp_path, figs=False)
    assert (tmp_path / "index.html").exists()
    payload = json.loads((tmp_path / "dashboard.json").read_text())
    assert payload["cycles"][0]["n"] == 1
    assert result["summary"]["cycles"] == len(payload["cycles"])
    assert len(payload["cycles"]) == len(dash.load_cycles())


# --------------------------------------------------------------------------- #
# version snapshots
# --------------------------------------------------------------------------- #


def _copy_ledger(tmp_path: Path) -> Path:
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    for path in dash.LEDGER.glob("*.json"):
        (ledger / path.name).write_bytes(path.read_bytes())
    return ledger


def test_snapshot_creates_one_bundle_per_accepted_cycle(tmp_path):
    ledger = _copy_ledger(tmp_path)
    versions = tmp_path / "versions"
    result = snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=False)

    accepted = [c for c in dash.load_cycles(ledger) if c["accepted"]]
    assert len(result["created"]) == len(accepted)
    dirs = sorted(p.name for p in versions.glob("v*"))
    assert dirs == [f"v{i:03d}" for i in range(1, len(accepted) + 1)]

    first = json.loads((versions / "v001" / "manifest.json").read_text())
    assert first["run_id"] == accepted[0]["run_id"]
    assert first["perf_index"] == pytest.approx(accepted[0]["perf_index"])
    for name in snap.BUNDLE_FILES:
        assert (versions / "v001" / name).exists(), f"missing bundle file {name}"

    index = json.loads((versions / "index.json").read_text())
    assert index["count"] == len(accepted)
    assert index["latest"] == dirs[-1]


def test_snapshot_is_idempotent(tmp_path):
    ledger = _copy_ledger(tmp_path)
    versions = tmp_path / "versions"
    first = snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=False)
    second = snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=False)

    assert first["created"] and not second["created"], "re-running must create nothing"
    manifest = (versions / "v001" / "manifest.json").read_text()
    snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=False)
    assert (versions / "v001" / "manifest.json").read_text() == manifest, "bundles are immutable"


def test_snapshot_ledger_copy_is_byte_identical(tmp_path):
    ledger = _copy_ledger(tmp_path)
    versions = tmp_path / "versions"
    result = snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=False)
    run_id = result["created"][0]["run_id"]
    source = next(p for p in ledger.glob("*.json") if run_id in p.name)
    copied = versions / "v001" / "ledger.jsonl"
    assert copied.read_bytes() == source.read_bytes()


def test_metrics_csv_is_parseable(tmp_path):
    import csv

    ledger = _copy_ledger(tmp_path)
    versions = tmp_path / "versions"
    snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=False)
    with (versions / "v001" / "metrics.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    assert [r["case"] for r in rows] == list(dash.CASES)
    for row in rows:
        assert float(row["ratio_vs_baseline"]) > 0


def test_version_manifests_render_in_dashboard(tmp_path):
    ledger = _copy_ledger(tmp_path)
    versions = tmp_path / "versions"
    snap.snapshot(ledger_dir=ledger, versions_dir=versions, latest_only=False)

    model = dash.build_model(dash.load_cycles(ledger), dash.load_versions(versions), dash.git_meta())
    html = dash.render_html(model)
    assert "还没有版本快照" not in html
    assert "v001" in html
    assert model["versions"], "dashboard must list the snapshots"


def test_load_versions_survives_malformed_index(tmp_path):
    """A junk versions/index.json must not abort the whole static build.

    ``index.json`` is an auxiliary convenience: every version's ground truth is
    its own ``manifest.json``.  The loader used to catch only JSONDecodeError and
    then call ``item.get(...)`` on whatever the file held, so an empty list, a
    string entry, or a directory in its place raised out of ``load_versions``
    and killed the dashboard build even though all manifests were readable.
    """
    shapes = {
        "empty_list": ("[]", False),
        "string_entry": ('{"versions": ["v001"]}', False),
        "not_an_object": ('"v001"', False),
        "directory": (None, True),
    }
    for name, (text, as_dir) in shapes.items():
        root = tmp_path / name
        (root / "v001").mkdir(parents=True)
        (root / "v001" / "manifest.json").write_text(
            json.dumps({"version": "v001", "created_at": "2026-11-30T00:55:53+0800"})
        )
        if as_dir:
            (root / "index.json").mkdir()
        else:
            (root / "index.json").write_text(text)
        assert [v["version"] for v in dash.load_versions(root)] == ["v001"], name


def test_load_versions_reads_the_real_index(tmp_path):
    """The guard must not drop the index-only entries it exists to merge."""
    root = tmp_path / "v"
    (root / "v001").mkdir(parents=True)
    (root / "v001" / "manifest.json").write_text(json.dumps({"version": "v001"}))
    (root / "index.json").write_text(json.dumps({"versions": [{"version": "v002"}]}))
    assert [v["version"] for v in dash.load_versions(root)] == ["v001", "v002"]


def test_a_corrupt_manifest_stops_the_build(tmp_path):
    """A shipped release must never be dropped from the board in silence.

    ``versions/vNNN/manifest.json`` is the ground truth for that version, so a
    manifest that is present but unreadable is not "a version to skip": the
    board, the live bundle and the release surface a human reads would all lose
    a release with nothing printed.  A *missing* manifest stays legitimate (a
    fresh clone has no versions dir at all), which is why the glob -- not an
    exception -- carries that case.
    """
    root = tmp_path / "v"
    for name in ("v001", "v002"):
        (root / name).mkdir(parents=True)
        (root / name / "manifest.json").write_text(json.dumps({"version": name}))
    assert [v["version"] for v in dash.load_versions(root)] == ["v001", "v002"]

    (root / "v002" / "manifest.json").write_text('{"version": "v002", "perf_index": 1.0')
    with pytest.raises(ValueError, match="v002/manifest.json"):
        dash.load_versions(root)

    (root / "v002" / "manifest.json").write_text('["v002"]')
    with pytest.raises(ValueError, match="not a JSON object"):
        dash.load_versions(root)


def test_an_unreadable_index_is_still_tolerated(tmp_path):
    """The auxiliary index keeps its old trade-off: junk loses only index-only rows.

    ``index.json`` is a convenience list, not ground truth -- every version's
    record is its own ``manifest.json`` -- so a junk index must not abort a build
    whose manifests are all readable.  Only the *manifest* half is load-bearing.
    """
    root = tmp_path / "v"
    (root / "v001").mkdir(parents=True)
    (root / "v001" / "manifest.json").write_text(json.dumps({"version": "v001"}))
    (root / "index.json").write_text("not json at all")
    assert [v["version"] for v in dash.load_versions(root)] == ["v001"]


# --------------------------------------------------------------------------- #
# headline row selection (cycle 055559)
# --------------------------------------------------------------------------- #


def _headline_cycle(run_id, decision, accepted, b1, b8, prefill, perf_index=1.0):
    return {
        "run_id": run_id, "decision": decision, "accepted": accepted,
        "perf_index": perf_index, "cumulative": 1.0,
        "cases": {
            "decode_b1": {"candidate": b1},
            "decode_b8": {"candidate": b8},
            "prefill_512": {"candidate": prefill},
        },
    }


def test_headline_ignores_a_newer_rejected_experiment():
    """The B1/B8/TTFT cards are the released level, so a rejected attempt that
    happened to measure must not overwrite them (cycle 055559: run 130001,
    B8 82.38, owned the cards while the last accepted release was 78.76)."""
    cycles = [
        _headline_cycle("900000", "rejected", False, 5.5, 30.0, 1400.0),
        _headline_cycle("900001", "accepted", True, 15.936, 78.764, 901.63, 1.0995),
        _headline_cycle("900002", "rejected", False, 16.44, 82.38, 901.73, 0.9888),
    ]
    model = dash.build_model(cycles, [], dash.git_meta())

    assert model["summary"]["latest_cycle"] == "900001"
    assert model["summary"]["latest_perf_index"] == 1.0995
    assert model["summary"]["b8"] == 78.764
    assert model["summary"]["b8_delta"] == "+162.5% vs #1"


def test_headline_falls_back_to_the_newest_measured_row_when_nothing_was_accepted():
    cycles = [
        _headline_cycle("900000", "rejected", False, 5.5, 30.0, 1400.0),
        _headline_cycle("900001", "rejected", False, 16.44, 82.38, 901.73, 0.9888),
    ]
    model = dash.build_model(cycles, [], dash.git_meta())

    assert model["summary"]["latest_cycle"] == "900001"
    assert model["summary"]["b8"] == 82.38


def test_the_committed_board_headlines_an_accepted_cycle():
    """Guards the real archive, not just the selector: the published summary
    must name a cycle whose ledger row re-derives as accepted."""
    cycles = dash.load_cycles()
    model = dash.build_model(cycles, dash.load_versions(), dash.git_meta())
    accepted = [c for c in cycles if c["accepted"]]
    assert accepted, "ledger has no accepted cycle"
    assert model["summary"]["latest_cycle"] == accepted[-1]["run_id"]
    assert model["summary"]["b8"] == accepted[-1]["cases"]["decode_b8"]["candidate"]

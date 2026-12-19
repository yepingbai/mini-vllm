"""A13 must compare a bundle's trend payload with the manifest beside it.

``trend.json`` is the version's point on the global curve: it restates this
cycle's ``perf_index``, the ``cumulative`` chain and the ``gate`` bar, and it
carries the run's own entry as the last point -- the numbers the trend chart and
the dashboard row draw.  It sits in the same immutable directory as the manifest
and nothing read it: the inventory arm only proved the file was present, so a
bundle could carry a trend payload naming another bar or another multiplier and
every arm stayed green.

The comparison is value-for-value on the three scalars (``this_version_perf_index``
is the manifest's ``perf_index`` under the trend's own name) plus the identity and
the multipliers of the last point.  All eleven archived bundles agree, so this arm
adds a verdict without moving any existing one.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402

VERSIONS = ROOT / "benchmarks" / "results" / "versions"


def _pair(perf_index=1.25, cumulative=3.0, gate=1.03):
    """A manifest and the trend payload that agrees with it."""
    manifest = {"run_id": "900001", "decision": "accepted", "cycle": 7,
                "perf_index": perf_index, "cumulative": cumulative, "gate": gate}
    trend = {
        "this_version_perf_index": perf_index,
        "cumulative": cumulative,
        "gate": gate,
        "points": [
            {"run_id": "800001", "n": 6, "decision": "accepted",
             "perf_index": 1.1, "cumulative": 1.1},
            {"run_id": "900001", "n": 7, "decision": "accepted",
             "perf_index": perf_index, "cumulative": cumulative},
        ],
    }
    return manifest, trend


def _drift(manifest, trend) -> list[str]:
    return ce._a13_trend_drift(manifest, trend)


def test_an_agreeing_payload_has_no_problems():
    manifest, trend = _pair()

    assert _drift(manifest, trend) == []


def test_a_restated_perf_index_that_disagrees_is_named():
    manifest, trend = _pair()
    trend["this_version_perf_index"] = 1.30

    problems = _drift(manifest, trend)

    assert any("this_version_perf_index" in p for p in problems), problems


def test_a_restated_gate_bar_that_disagrees_is_named():
    manifest, trend = _pair()
    trend["gate"] = 1.05

    problems = _drift(manifest, trend)

    assert any("gate" in p for p in problems), problems


def test_a_restated_cumulative_that_disagrees_is_named():
    manifest, trend = _pair()
    trend["cumulative"] = 3.5

    problems = _drift(manifest, trend)

    assert any("cumulative" in p for p in problems), problems


def test_a_last_point_naming_another_run_is_named():
    manifest, trend = _pair()
    trend["points"][-1]["run_id"] = "900002"

    problems = _drift(manifest, trend)

    assert any("run_id" in p and "900002" in p for p in problems), problems


def test_a_last_point_naming_another_decision_is_named():
    manifest, trend = _pair()
    trend["points"][-1]["decision"] = "rejected"

    problems = _drift(manifest, trend)

    assert any("decision" in p for p in problems), problems


def test_a_payload_without_points_places_the_version_nowhere():
    manifest, trend = _pair()
    trend.pop("points")

    problems = _drift(manifest, trend)

    assert any("points" in p for p in problems), problems


def test_a_payload_that_is_not_an_object_is_named():
    manifest, _ = _pair()

    problems = _drift(manifest, ["not", "an", "object"])

    assert problems and "list" in problems[0], problems


def _tree(tmp_path: Path, run_id: str = "033005") -> Path:
    """A minimal archive holding one real frozen bundle and its accepted row."""
    bundle = tmp_path / "benchmarks" / "results" / "versions" / "v011"
    bundle.parent.mkdir(parents=True)
    shutil.copytree(VERSIONS / "v011", bundle)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    frozen = (bundle / "ledger.jsonl").read_bytes()
    row = json.loads(frozen)
    assert row["run_id"] == run_id and row["decision"] == "accepted"
    # the byte arm compares this file with the frozen copy, so it must be the
    # copy, not a re-serialization of the same object.
    (ledger / f"{run_id}.json").write_bytes(frozen)
    return tmp_path / "benchmarks"


def _scan(tree: Path):
    rep, counts = [], []
    ce.check_ledger_bundles(rep, [str(tree)], counts)
    return rep, counts


def test_a_faithful_bundle_survives_the_curve_arm(tmp_path):
    tree = _tree(tmp_path)

    rep, _ = _scan(tree)

    assert rep == [], rep


def test_a_bundle_whose_curve_names_another_bar_is_refused(tmp_path):
    tree = _tree(tmp_path)
    tpath = tree / "results" / "versions" / "v011" / "trend.json"
    trend = json.loads(tpath.read_text())
    trend["gate"] = 1.05
    tpath.write_text(json.dumps(trend, indent=1))

    rep, _ = _scan(tree)

    assert [f["check"] for f in rep] == ["A13-trend-drift"], rep
    assert rep[0]["level"] == "ERROR"
    assert "gate" in rep[0]["msg"], rep[0]["msg"]


def test_every_frozen_bundle_agrees_with_its_own_curve():
    blamed = []
    for manifest_path in sorted(VERSIONS.glob("v*/manifest.json")):
        manifest = json.loads(manifest_path.read_text())
        trend = json.loads((manifest_path.parent / "trend.json").read_text())
        if _drift(manifest, trend):
            blamed.append(manifest_path.parent.name)

    assert blamed == [], blamed

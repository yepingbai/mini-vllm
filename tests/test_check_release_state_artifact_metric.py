"""The artifact's headline metric must be the row's headline metric.

1239 pairs state ``perf_index`` in both the gate artifact and the ledger row and
they agree to within 7e-8 (``045005`` rounds 0.9947289307 to six places); the
pins hold that rounding as the same measurement and hold a larger gap apart as
two different ones.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _pair(root, run, artifact_value, row_value, *, field="perf_index"):
    gate = Path(root) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "no_gate.json").write_text(json.dumps({field: artifact_value}))
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps({field: row_value}))


def test_the_same_number_is_green(tmp_path):
    _pair(tmp_path, "120000", 1.0301, 1.0301)
    assert crs._artifact_metric_unbound(tmp_path) == []


def test_a_rounded_spelling_is_green(tmp_path):
    _pair(tmp_path, "045005", 0.994729, 0.9947289307976362)
    assert crs._artifact_metric_unbound(tmp_path) == []


def test_a_different_measurement_is_red(tmp_path):
    _pair(tmp_path, "120001", 1.0301, 1.02)
    problems = crs._artifact_metric_unbound(tmp_path)
    assert len(problems) == 1 and "1.02" in problems[0]


def test_a_gap_just_over_the_tolerance_is_red(tmp_path):
    _pair(tmp_path, "120002", 1.03, 1.030002)
    assert len(crs._artifact_metric_unbound(tmp_path)) == 1


def test_a_non_numeric_artifact_value_is_reported(tmp_path):
    _pair(tmp_path, "120003", "n/a", 1.03)
    problems = crs._artifact_metric_unbound(tmp_path)
    assert len(problems) == 1 and "not a number" in problems[0]


def test_a_missing_artifact_value_is_not_judged(tmp_path):
    _pair(tmp_path, "120004", None, 1.03)
    assert crs._artifact_metric_unbound(tmp_path) == []


def test_a_missing_row_value_is_not_judged(tmp_path):
    _pair(tmp_path, "120005", 1.03, None)
    assert crs._artifact_metric_unbound(tmp_path) == []


def test_a_run_without_a_ledger_row_is_not_judged(tmp_path):
    gate = Path(tmp_path) / "benchmarks" / "results" / "gates" / "120006"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(json.dumps({"perf_index": 1.03}))
    assert crs._artifact_metric_unbound(tmp_path) == []


def test_gate_json_is_judged_like_no_gate(tmp_path):
    gate = Path(tmp_path) / "benchmarks" / "results" / "gates" / "120007"
    gate.mkdir(parents=True)
    (gate / "gate.json").write_text(json.dumps({"perf_index": 1.0}))
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "120007.json").write_text(json.dumps({"perf_index": 1.03}))
    assert len(crs._artifact_metric_unbound(tmp_path)) == 1


def test_the_rounding_case_is_the_known_exception():
    gate = ROOT / "benchmarks/results/gates/045005"
    artifact = gate / "no_gate.json" if (gate / "no_gate.json").exists() else gate / "gate.json"
    record = json.loads(artifact.read_text())
    row = json.loads((ROOT / "benchmarks/ledger/045005.json").read_text())
    assert record["perf_index"] != row["perf_index"]
    assert abs(float(record["perf_index"]) - float(row["perf_index"])) < 1e-6


def test_the_real_archive_is_green():
    assert crs._artifact_metric_unbound(ROOT) == []


def test_the_arm_is_wired_into_the_check_list():
    source = (ROOT / "scripts" / "check_release_state.py").read_text()
    assert "bad_metric" in source

"""A gate that says it passed must publish a metric that clears the bar.

1249 artifacts state a boolean verdict beside a numeric index: the 1245 that
reject sit below 1.03 except 210135 (1.0311) and 215701 (1.0609), which were
rejected for another reason, and the 2 that pass both clear the bar.  The pins
hold a pass above the bar green, a pass below it red, and a rejection beside
any number unjudged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _artifact(root, run, **fields):
    gate = Path(root) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / fields.pop("_name", "gate.json")).write_text(json.dumps(fields))
    return gate


def test_a_pass_above_the_bar_is_green(tmp_path):
    _artifact(tmp_path, "120000", passed=True, perf_index=1.0311)
    assert crs._artifact_verdict_metric_unbound(tmp_path) == []


def test_a_pass_at_the_bar_is_green(tmp_path):
    _artifact(tmp_path, "120001", passed=True, perf_index=1.03)
    assert crs._artifact_verdict_metric_unbound(tmp_path) == []


def test_a_pass_below_the_bar_is_red(tmp_path):
    _artifact(tmp_path, "120002", passed=True, perf_index=1.0299)
    problems = crs._artifact_verdict_metric_unbound(tmp_path)
    assert len(problems) == 1 and "passed=true" in problems[0]


def test_a_rejection_below_the_bar_is_not_judged(tmp_path):
    _artifact(tmp_path, "120003", passed=False, perf_index=0.99)
    assert crs._artifact_verdict_metric_unbound(tmp_path) == []


def test_a_rejection_above_the_bar_is_not_judged(tmp_path):
    _artifact(tmp_path, "210135", passed=False, perf_index=1.0311)
    assert crs._artifact_verdict_metric_unbound(tmp_path) == []


def test_a_missing_verdict_is_not_judged(tmp_path):
    _artifact(tmp_path, "120004", perf_index=0.99)
    assert crs._artifact_verdict_metric_unbound(tmp_path) == []


def test_a_missing_index_is_not_judged(tmp_path):
    _artifact(tmp_path, "120005", passed=True)
    assert crs._artifact_verdict_metric_unbound(tmp_path) == []


def test_a_non_numeric_index_is_not_judged(tmp_path):
    _artifact(tmp_path, "120006", passed=True, perf_index="n/a")
    assert crs._artifact_verdict_metric_unbound(tmp_path) == []


def test_a_boolean_index_is_not_judged(tmp_path):
    _artifact(tmp_path, "120007", passed=True, perf_index=True)
    assert crs._artifact_verdict_metric_unbound(tmp_path) == []


def test_a_non_boolean_verdict_is_not_judged(tmp_path):
    _artifact(tmp_path, "120008", passed="yes", perf_index=0.5)
    assert crs._artifact_verdict_metric_unbound(tmp_path) == []


def test_no_gate_artifacts_are_judged_like_gate(tmp_path):
    _artifact(tmp_path, "120009", _name="no_gate.json", passed=True, perf_index=0.9)
    assert len(crs._artifact_verdict_metric_unbound(tmp_path)) == 1


def test_the_real_archive_is_green():
    assert crs._artifact_verdict_metric_unbound(ROOT) == []


def test_the_two_passing_artifacts_clear_the_bar():
    passing = []
    for name in ("gate.json", "no_gate.json"):
        for path in (ROOT / "benchmarks/results/gates").glob(f"*/{name}"):
            record = json.loads(path.read_text())
            if record.get("passed") is True:
                passing.append((path.parent.name, record["perf_index"]))
    assert len(passing) >= 2
    assert all(index >= crs.GATE_PERF_BAR for _, index in passing)


def test_the_arm_is_wired_into_the_check_list():
    source = (ROOT / "scripts" / "check_release_state.py").read_text()
    assert "bad_verdict_metric" in source

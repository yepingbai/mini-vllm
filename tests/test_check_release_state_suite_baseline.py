"""The suite size a round quotes as its baseline must be the one its suite holds.

The artifact repeats four counts from the suite it cites, and the same block
carries the baseline the round was measured against -- the number its delta is a
delta against.  The four counts were bound; the baseline was not.

Measured: 476 artifacts whose citation resolves and where both sides state an
integer, and all 476 agree.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _case(root, run, quoted, held, name="no_gate.json"):
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    record = folder / "pytest.json"
    record.write_text(json.dumps(held))
    payload = {"test_suite": {"artifact": str(record)}} if quoted is not None else {"test_suite": {}}
    if quoted is not None:
        payload["test_suite"] = {"artifact": str(record), "baseline": quoted}
    (folder / name).write_text(json.dumps(payload))
    return folder


def test_a_baseline_the_suite_holds_is_green(tmp_path):
    _case(tmp_path, "210000", 1029, {"baseline": 1029})
    assert crs._artifact_suite_counts_unbound(tmp_path) == []


def test_a_baseline_the_suite_does_not_hold_is_red(tmp_path):
    _case(tmp_path, "210001", 1029, {"baseline": 1014})
    bad = crs._artifact_suite_counts_unbound(tmp_path)
    assert len(bad) == 1 and "baseline=1029" in bad[0] and "1014" in bad[0]


def test_the_text_names_the_artifact_and_the_run(tmp_path):
    _case(tmp_path, "210002", 1, {"baseline": 2})
    text = crs._artifact_suite_counts_unbound(tmp_path)[0]
    assert text.startswith("210002:") and "no_gate.json" in text


def test_a_gate_artifact_is_judged_too(tmp_path):
    _case(tmp_path, "210003", 3, {"baseline": 4}, name="gate.json")
    bad = crs._artifact_suite_counts_unbound(tmp_path)
    assert len(bad) == 1 and "gate.json" in bad[0]


def test_a_suite_without_a_baseline_is_not_judged(tmp_path):
    """The early rounds wrote no baseline at all, on both sides."""
    _case(tmp_path, "210004", None, {"baseline": 7})
    assert crs._artifact_suite_counts_unbound(tmp_path) == []


def test_a_quote_without_a_baseline_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "210005"
    folder.mkdir(parents=True)
    (folder / "pytest.json").write_text(json.dumps({"baseline": 7}))
    (folder / "no_gate.json").write_text(json.dumps({"test_suite": {"artifact": str(folder / "pytest.json")}}))
    assert crs._artifact_suite_counts_unbound(tmp_path) == []


def test_a_spelled_baseline_is_not_a_count(tmp_path):
    _case(tmp_path, "210006", "1029", {"baseline": 1014})
    assert crs._artifact_suite_counts_unbound(tmp_path) == []


def test_a_boolean_baseline_is_not_a_count(tmp_path):
    _case(tmp_path, "210007", True, {"baseline": 1})
    assert crs._artifact_suite_counts_unbound(tmp_path) == []


def test_a_float_baseline_is_not_a_count(tmp_path):
    _case(tmp_path, "210008", 1.5, {"baseline": 2})
    assert crs._artifact_suite_counts_unbound(tmp_path) == []


def test_an_artifact_without_a_citation_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "210009"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text(json.dumps({"test_suite": {"baseline": 1}}))
    assert crs._artifact_suite_counts_unbound(tmp_path) == []


def test_a_citation_that_names_no_file_is_not_judged(tmp_path):
    _case(tmp_path, "210010", 1, {"baseline": 2})
    (Path(tmp_path) / "benchmarks/results/gates/210010/pytest.json").unlink()
    assert crs._artifact_suite_counts_unbound(tmp_path) == []


def test_the_passed_slot_is_still_judged(tmp_path):
    """Adding a slot must not stop the four older ones."""
    folder = _case(tmp_path, "210011", 10, {"passed": 9, "baseline": 10})
    (folder / "no_gate.json").write_text(json.dumps(
        {"test_suite": {"artifact": str(folder / "pytest.json"), "passed": 11, "baseline": 10}}))
    bad = crs._artifact_suite_counts_unbound(tmp_path)
    assert len(bad) == 1 and "passed=11" in bad[0]


def test_two_bad_slots_are_both_reported(tmp_path):
    folder = _case(tmp_path, "210012", 10, {"passed": 9, "baseline": 8})
    (folder / "no_gate.json").write_text(json.dumps(
        {"test_suite": {"artifact": str(folder / "pytest.json"), "passed": 11, "baseline": 10}}))
    assert len(crs._artifact_suite_counts_unbound(tmp_path)) == 2


def test_a_record_that_is_not_a_mapping_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "210013"
    folder.mkdir(parents=True)
    (folder / "pytest.json").write_text(json.dumps([1]))
    (folder / "no_gate.json").write_text(json.dumps(
        {"test_suite": {"artifact": str(folder / "pytest.json"), "baseline": 1}}))
    assert crs._artifact_suite_counts_unbound(tmp_path) == []


def test_an_empty_tree_is_green(tmp_path):
    assert crs._artifact_suite_counts_unbound(tmp_path) == []

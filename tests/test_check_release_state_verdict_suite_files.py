"""A verdict states the slice size its own pytest record ran."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _a_verdict_states_the_files_its_own_suite_ran_unbound as arm

RUN = "140235"


def build(
    tmp_path: Path,
    suite: object = None,
    record: object = None,
    run_id: str = RUN,
    name: str = "no_gate.json",
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if suite is None:
        suite = {"artifact": f"benchmarks/results/gates/{run_id}/pytest.json", "files": 565}
    if record is None:
        record = {"files": 565, "passed": 8684}
    (base / name).write_text(json.dumps({"test_suite": suite}), encoding="utf-8")
    if record is not False:
        (base / "pytest.json").write_text(json.dumps(record), encoding="utf-8")
    return tmp_path


def test_a_verdict_that_states_the_slice_it_ran_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_gate_verdict_is_judged_too(tmp_path: Path) -> None:
    build(tmp_path, name="gate.json")
    assert arm(tmp_path) == []


def test_a_larger_slice_than_the_record_ran_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, suite={"files": 8}, record={"files": 565})
    report = arm(tmp_path)
    assert len(report) == 1
    assert RUN in report[0]


def test_a_smaller_slice_than_the_record_ran_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, suite={"files": 565}, record={"files": 8})
    assert len(arm(tmp_path)) == 1


def test_a_verdict_with_no_test_suite_block_is_clean(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / RUN
    base.mkdir(parents=True, exist_ok=True)
    (base / "no_gate.json").write_text(json.dumps({"decision": "rejected"}), encoding="utf-8")
    (base / "pytest.json").write_text(json.dumps({"files": 8}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_suite_block_without_files_is_clean(tmp_path: Path) -> None:
    build(tmp_path, suite={"artifact": "pytest.json"}, record={"files": 8})
    assert arm(tmp_path) == []


def test_a_non_integer_slice_on_the_verdict_is_clean(tmp_path: Path) -> None:
    build(tmp_path, suite={"files": "565"}, record={"files": 565})
    assert arm(tmp_path) == []


def test_a_boolean_slice_on_the_verdict_is_clean(tmp_path: Path) -> None:
    build(tmp_path, suite={"files": True}, record={"files": 565})
    assert arm(tmp_path) == []


def test_a_record_without_files_is_clean(tmp_path: Path) -> None:
    build(tmp_path, suite={"files": 565}, record={"passed": 1})
    assert arm(tmp_path) == []


def test_a_missing_record_is_clean(tmp_path: Path) -> None:
    build(tmp_path, suite={"files": 565}, record=False)
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_clean(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / RUN
    base.mkdir(parents=True, exist_ok=True)
    (base / "no_gate.json").write_text(json.dumps({"test_suite": {"files": 565}}), encoding="utf-8")
    (base / "pytest.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_zero_slice_beside_a_zero_record_is_clean(tmp_path: Path) -> None:
    build(tmp_path, suite={"files": 0}, record={"files": 0})
    assert arm(tmp_path) == []


def test_the_report_names_the_run_and_both_counts(tmp_path: Path) -> None:
    build(tmp_path, suite={"files": 8}, record={"files": 565})
    report = arm(tmp_path)
    assert "8" in report[0] and "565" in report[0]


def test_two_rounds_are_each_judged_against_their_own_record(tmp_path: Path) -> None:
    build(tmp_path, suite={"files": 8}, record={"files": 8}, run_id="111111")
    build(tmp_path, suite={"files": 9}, record={"files": 565}, run_id="222222")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "222222" in report[0]


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []

"""A regression matrix names at least two non-blank cases."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_regression_matrix_names_at_least_two_cases_unbound as arm,
)

RUN = "181642"


def build(
    tmp_path: Path,
    matrix: object = None,
    evidence: object = None,
    run_id: str = RUN,
    name: str = "no_gate.json",
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    doc: dict[str, object] = {"cycle": run_id}
    if evidence is not None:
        doc["correctness_evidence"] = evidence
    elif matrix is not None:
        doc["correctness_evidence"] = {"regression_matrix": matrix}
    (base / name).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


GOOD = ["M1 delete `reason` -> refused (A3-required)", "clean record -> exit 0, 0 errors"]


def test_a_two_case_matrix_is_clean(tmp_path: Path) -> None:
    build(tmp_path, matrix=GOOD)
    assert arm(tmp_path) == []


def test_a_gate_row_files_the_same_matrix(tmp_path: Path) -> None:
    build(tmp_path, matrix=GOOD, name="gate.json")
    assert arm(tmp_path) == []


def test_a_one_case_matrix_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, matrix=[GOOD[0]])
    bad = arm(tmp_path)
    assert len(bad) == 1 and "1 case(s)" in bad[0]


def test_an_empty_matrix_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, matrix=[])
    bad = arm(tmp_path)
    assert len(bad) == 1 and "0 case(s)" in bad[0]


def test_a_blank_case_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, matrix=[GOOD[0], "   "])
    bad = arm(tmp_path)
    assert len(bad) == 1 and "case 1" in bad[0]


def test_a_non_string_case_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, matrix=[GOOD[0], {"case": "M2"}])
    bad = arm(tmp_path)
    assert len(bad) == 1 and "case 1" in bad[0]


def test_a_null_case_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, matrix=[GOOD[0], None])
    assert len(arm(tmp_path)) == 1


def test_a_matrix_that_is_a_string_is_clean(tmp_path: Path) -> None:
    build(tmp_path, matrix="M1 delete reason -> refused; M2 blank reason -> refused")
    assert arm(tmp_path) == []


def test_no_evidence_block_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_evidence_without_a_matrix_is_clean(tmp_path: Path) -> None:
    build(tmp_path, evidence={"positive_control": "32 passed"})
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_clean(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / RUN
    base.mkdir(parents=True, exist_ok=True)
    (base / "no_gate.json").write_text(json.dumps([GOOD]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_clean(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / RUN
    base.mkdir(parents=True, exist_ok=True)
    (base / "no_gate.json").write_text("{oops", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_other_json_files_beside_the_verdict_are_ignored(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / RUN
    base.mkdir(parents=True, exist_ok=True)
    (base / "pytest.json").write_text(
        json.dumps({"correctness_evidence": {"regression_matrix": []}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_the_report_names_the_round_it_flags(tmp_path: Path) -> None:
    build(tmp_path, matrix=[GOOD[0]])
    bad = arm(tmp_path)
    assert len(bad) == 1 and bad[0].startswith(f"{RUN} ")

"""An accuracy case is written with the fields its siblings carry."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _an_accuracy_case_carries_the_fields_its_siblings_carry_unbound as arm,
)

FULL = {
    "id": "g0",
    "prompt": "hello",
    "expected_token_ids": [1, 2],
    "actual_token_ids": [1, 2],
    "exact": True,
    "first_mismatch": None,
}


def case(**drop: object) -> dict[str, object]:
    return {k: v for k, v in FULL.items() if k not in drop}


def build(tmp_path: Path, cases: object, name: str = "221900") -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "accuracy.json").write_text(json.dumps({"cases": cases}), encoding="utf-8")
    return tmp_path


def test_whole_cases_are_clean(tmp_path: Path) -> None:
    assert arm(build(tmp_path, [case(), case()])) == []


def test_one_truncated_case_is_flagged(tmp_path: Path) -> None:
    report = arm(build(tmp_path, [case(), case(), case(expected_token_ids=None)]))
    assert len(report) == 1
    assert "gates/221900/accuracy.json" in report[0]


def test_the_missing_field_is_named(tmp_path: Path) -> None:
    assert "without expected_token_ids" in arm(build(tmp_path, [case(), case(expected_token_ids=None)]))[0]


def test_an_extra_field_is_named(tmp_path: Path) -> None:
    report = arm(build(tmp_path, [case(), dict(case(), note="x")]))
    assert len(report) == 1 and "with note" in report[0]


def test_the_truncated_cases_are_counted(tmp_path: Path) -> None:
    report = arm(build(tmp_path, [case(), case(), case(first_mismatch=None, exact=None)]))
    assert "2 case(s)" in report[0]


def test_a_uniformly_short_artifact_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, [case(first_mismatch=None), case(first_mismatch=None)])) == []


def test_a_single_case_is_whole_with_itself(tmp_path: Path) -> None:
    assert arm(build(tmp_path, [case()])) == []


def test_two_artifacts_are_judged_separately(tmp_path: Path) -> None:
    build(tmp_path, [case()], name="100000")
    build(tmp_path, [case(), case(prompt=None)], name="100001")
    report = arm(tmp_path)
    assert len(report) == 1 and "100001" in report[0]


def test_an_empty_case_list_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, [])) == []


def test_cases_that_are_not_a_list_are_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, {"g0": case()})) == []


def test_a_case_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    assert arm(build(tmp_path, [case(), "not a case"])) == []


def test_a_file_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, [])) == []


def test_an_unreadable_file_is_skipped(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "221900"
    base.mkdir(parents=True)
    (base / "accuracy.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_cases_have_no_readable_fields(tmp_path: Path) -> None:
    assert arm(build(tmp_path, [{}, {}])) == []

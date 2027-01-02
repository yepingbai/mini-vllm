"""An accuracy artifact files each case id once."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _an_accuracy_artifact_files_each_case_id_once_unbound as arm,
)


_MISSING: object = object()


def build(tmp_path: Path, cases: object = _MISSING, name: str = "185513") -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"run_id": name, "mode": "exact"}
    if cases is not _MISSING:
        payload["cases"] = cases
    (base / "accuracy.json").write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def case(cid: object, exact: bool = True) -> dict[str, object]:
    return {"id": cid, "exact": exact, "expected_token_ids": [1, 2], "actual_token_ids": [1, 2]}


def test_twelve_distinct_ids_are_clean(tmp_path: Path) -> None:
    assert arm(build(tmp_path, [case(f"g{i}") for i in range(12)])) == []


def test_two_records_under_one_id_are_flagged(tmp_path: Path) -> None:
    report = arm(build(tmp_path, [case("g1"), case("g2"), case("g1")]))
    assert len(report) == 1
    assert "'g1'" in report[0]
    assert "2 times" in report[0]
    assert "185513" in report[0]


def test_three_records_under_one_id_count_three(tmp_path: Path) -> None:
    report = arm(build(tmp_path, [case("g1"), case("g1"), case("g1")]))
    assert len(report) == 1 and "3 times" in report[0]


def test_two_duplicated_ids_report_both(tmp_path: Path) -> None:
    report = arm(build(tmp_path, [case("a"), case("a"), case("b"), case("b")]))
    assert len(report) == 2


def test_a_missing_cases_list_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path)) == []


def test_an_empty_cases_list_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, [])) == []


def test_a_non_string_id_is_not_a_name(tmp_path: Path) -> None:
    assert arm(build(tmp_path, [case(1), case(1)])) == []


def test_a_missing_id_is_not_a_name(tmp_path: Path) -> None:
    assert arm(build(tmp_path, [{"exact": True}, {"exact": True}])) == []


def test_cases_that_are_not_objects_are_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, ["g1", "g1"])) == []


def test_a_cases_value_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, {"g1": 1})) == []


def test_two_files_each_duplicating_report_separately(tmp_path: Path) -> None:
    root = build(tmp_path, [case("a"), case("a")], name="185514")
    build(root, [case("b"), case("b")], name="185515")
    assert len(arm(root)) == 2


def test_a_clean_file_beside_a_dirty_one_is_not_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, [case("a"), case("b")], name="185516")
    build(root, [case("a"), case("a")], name="185517")
    report = arm(root)
    assert len(report) == 1 and "185517" in report[0]


def test_a_file_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "185513"
    base.mkdir(parents=True, exist_ok=True)
    (base / "accuracy.json").write_text("[1, 2]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_repo_with_no_gate_archive_reports_nothing(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_same_id_in_two_files_is_not_a_collision(tmp_path: Path) -> None:
    root = build(tmp_path, [case("g1")], name="185518")
    build(root, [case("g1")], name="185519")
    assert arm(root) == []

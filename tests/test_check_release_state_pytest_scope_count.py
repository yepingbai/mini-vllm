"""A round's scope note counts the slice its own command ran."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_pytest_scope_counts_the_files_its_suite_ran_unbound as arm,
)

RUN = "215858"
MODULE = "tests/test_check_release_state_pytest_scope_count.py"


def build(
    tmp_path: Path,
    scope: object = None,
    files: object = None,
    run_id: str = RUN,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    doc: dict[str, object] = {"cycle": run_id}
    if scope is not None:
        doc["scope"] = scope
    if files is not None:
        doc["files"] = files
    (base / "pytest.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_scope_one_file_ahead_of_the_slice_is_clean(tmp_path: Path) -> None:
    build(tmp_path, f"the 573 files the previous round ran plus {MODULE}", 574)
    assert arm(tmp_path) == []


def test_a_small_slice_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "the 2 files the previous round ran plus tests/test_new.py", 3)
    assert arm(tmp_path) == []


def test_a_scope_with_no_count_is_clean(tmp_path: Path) -> None:
    build(tmp_path, f"every file under tests plus {MODULE}", 574)
    assert arm(tmp_path) == []


def test_a_missing_scope_is_clean(tmp_path: Path) -> None:
    build(tmp_path, files=574)
    assert arm(tmp_path) == []


def test_a_scope_that_is_not_a_string_is_clean(tmp_path: Path) -> None:
    build(tmp_path, ["the 573 files the previous round ran"], 574)
    assert arm(tmp_path) == []


def test_a_missing_files_count_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "the 573 files the previous round ran plus one module")
    assert arm(tmp_path) == []


def test_a_boolean_files_count_is_clean(tmp_path: Path) -> None:
    build(tmp_path, "the 0 files the previous round ran plus one module", True)
    assert arm(tmp_path) == []


def test_a_scope_stating_its_own_total_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, f"the 574 files the previous round ran plus {MODULE}", 574)
    bad = arm(tmp_path)
    assert len(bad) == 1 and "which is 575 files" in bad[0]


def test_a_scope_two_files_short_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, "the 3 files the previous round ran plus two modules", 6)
    assert len(arm(tmp_path)) == 1


def test_a_scope_one_file_short_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, "the 10 files the previous round ran plus one module", 10)
    assert len(arm(tmp_path)) == 1


def test_a_grandfathered_round_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, "the 456 files the previous round ran plus one module", 456, run_id="190209")
    assert arm(tmp_path) == []


def test_every_grandfathered_round_is_skipped(tmp_path: Path) -> None:
    for index, run_id in enumerate(
        ["192438", "194631", "202428", "205334", "212302"]
    ):
        build(tmp_path, f"the {index} files the previous round ran plus one module", index, run_id=run_id)
        assert arm(tmp_path) == []


def test_a_pytest_record_that_is_not_an_object_is_clean(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / RUN
    base.mkdir(parents=True, exist_ok=True)
    (base / "pytest.json").write_text(json.dumps(["the 3 files"]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_only_the_round_whose_scope_is_short_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, "the 4 files the previous round ran plus one module", 5)
    build(tmp_path, "the 9 files the previous round ran plus one module", 9, run_id="201531")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "201531" in bad[0]


def test_a_tree_with_no_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []

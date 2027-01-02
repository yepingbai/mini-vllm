"""Tests for the pytest file count / tree size arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _pytest_file_count_is_a_slice_the_tree_holds_unbound as arm  # noqa: E402


def _tree(root: Path, count: int) -> None:
    folder = root / "tests"
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(count):
        (folder / f"test_mod{i}.py").write_text("def test_x():\n    assert True\n", encoding="utf-8")


def _record(root: Path, run: str, payload) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pytest.json").write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_tests_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "gates").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    _tree(tmp_path, 2)
    assert arm(tmp_path) == []


def test_a_record_without_files_is_ignored(tmp_path: Path) -> None:
    _tree(tmp_path, 2)
    _record(tmp_path, "123201", {"run_id": "123201"})
    assert arm(tmp_path) == []


def test_a_boolean_count_is_ignored(tmp_path: Path) -> None:
    _tree(tmp_path, 2)
    _record(tmp_path, "123201", {"files": True})
    assert arm(tmp_path) == []


def test_a_string_count_is_ignored(tmp_path: Path) -> None:
    _tree(tmp_path, 2)
    _record(tmp_path, "123201", {"files": "1"})
    assert arm(tmp_path) == []


def test_a_slice_of_one_of_three_modules_is_silent(tmp_path: Path) -> None:
    _tree(tmp_path, 3)
    _record(tmp_path, "123201", {"files": 1})
    assert arm(tmp_path) == []


def test_a_slice_of_exactly_the_tree_is_silent(tmp_path: Path) -> None:
    _tree(tmp_path, 3)
    _record(tmp_path, "123201", {"files": 3})
    assert arm(tmp_path) == []


def test_a_slice_larger_than_the_tree_is_one_finding(tmp_path: Path) -> None:
    _tree(tmp_path, 3)
    _record(tmp_path, "123201", {"files": 4})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "claims 4 files" in bad[0]


def test_a_hundred_thousand_file_slice_is_one_finding(tmp_path: Path) -> None:
    _tree(tmp_path, 2)
    _record(tmp_path, "123201", {"files": 100000})
    assert len(arm(tmp_path)) == 1


def test_a_zero_count_is_silent(tmp_path: Path) -> None:
    _tree(tmp_path, 2)
    _record(tmp_path, "123201", {"files": 0})
    assert arm(tmp_path) == []


def test_a_non_test_module_does_not_enlarge_the_tree(tmp_path: Path) -> None:
    _tree(tmp_path, 2)
    (tmp_path / "tests" / "conftest.py").write_text("", encoding="utf-8")
    (tmp_path / "tests" / "helpers.py").write_text("", encoding="utf-8")
    _record(tmp_path, "123201", {"files": 3})
    assert len(arm(tmp_path)) == 1


def test_one_contradiction_among_agreeing_records_is_one_finding(tmp_path: Path) -> None:
    _tree(tmp_path, 5)
    _record(tmp_path, "123201", {"files": 5})
    _record(tmp_path, "123202", {"files": 100})
    _record(tmp_path, "123203", {"files": 2})
    assert len(arm(tmp_path)) == 1


def test_a_list_shaped_document_is_refused_by_the_reader(tmp_path: Path) -> None:
    _tree(tmp_path, 2)
    folder = tmp_path / "benchmarks" / "results" / "gates" / "123201"
    folder.mkdir(parents=True)
    (folder / "pytest.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_pytest_file_count_is_a_slice_the_tree_holds_unbound(root)" in text
    assert "bad_pytest_file_count_is_a_slice_the_tree_holds" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a pytest record claims a slice larger than the tree" in text

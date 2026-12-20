"""Tests for the pytest scope-files arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _pytest_scope_files_unbound as arm  # noqa: E402


def _record(root: Path, run: str, files=None, **extra) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document: dict = {"run_id": run}
    if files is not None:
        document["files"] = files
    document.update(extra)
    (gate / "pytest.json").write_text(json.dumps(document), encoding="utf-8")


def _file(root: Path, name: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_record_without_a_files_list_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "181234")
    assert arm(tmp_path) == []


def test_an_empty_files_list_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "181234", [])
    assert arm(tmp_path) == []


def test_resolving_entries_are_silent(tmp_path: Path) -> None:
    _file(tmp_path, "tests/test_a.py")
    _file(tmp_path, "tests/test_b.py")
    _record(tmp_path, "181234", ["tests/test_a.py", "tests/test_b.py"])
    assert arm(tmp_path) == []


def test_a_missing_file_is_reported(tmp_path: Path) -> None:
    _file(tmp_path, "tests/test_a.py")
    _record(tmp_path, "181234", ["tests/test_a.py", "tests/test_gone.py"])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/181234/pytest.json" in rows[0]
    assert "tests/test_gone.py" in rows[0]


def test_a_directory_in_the_scope_is_not_a_file(tmp_path: Path) -> None:
    (tmp_path / "tests" / "test_dir.py").mkdir(parents=True)
    _record(tmp_path, "181234", ["tests/test_dir.py"])
    assert len(arm(tmp_path)) == 1


def test_a_repeated_entry_is_reported(tmp_path: Path) -> None:
    _file(tmp_path, "tests/test_a.py")
    _record(tmp_path, "181234", ["tests/test_a.py", "tests/test_a.py"])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "twice" in rows[0]


def test_the_same_path_spelled_differently_is_a_repeat(tmp_path: Path) -> None:
    _file(tmp_path, "tests/test_a.py")
    _record(tmp_path, "181234", ["tests/test_a.py", "./tests/test_a.py"])
    assert len(arm(tmp_path)) == 1


def test_a_traversal_entry_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "181234", ["../outside.py"])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "outside the tree" in rows[0]


def test_an_absolute_entry_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "181234", [str(tmp_path / "tests" / "test_a.py")])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "outside the tree" in rows[0]


def test_a_non_string_entry_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "181234", [12])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "not a path" in rows[0]


def test_a_blank_entry_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "181234", ["   "])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "not a path" in rows[0]


def test_a_malformed_record_is_skipped(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "181234"
    gate.mkdir(parents=True)
    (gate / "pytest.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_run_is_reported_separately(tmp_path: Path) -> None:
    _record(tmp_path, "181234", ["tests/test_gone.py"])
    _record(tmp_path, "181235", ["tests/test_also_gone.py"])
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("181234" in row for row in rows)
    assert any("181235" in row for row in rows)


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    source = Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py"
    text = source.read_text(encoding="utf-8")
    assert "_pytest_scope_files_unbound(root)" in text
    assert "bad_pytest_scope_files" in text
    root = Path(__file__).resolve().parents[1]
    assert arm(root) == []

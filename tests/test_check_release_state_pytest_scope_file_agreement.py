"""Tests for the pytest scope-file agreement arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _pytest_scope_file_agreement_unbound as arm  # noqa: E402


def _record(root: Path, run: str, files=None, scope=None) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document: dict = {"run_id": run}
    if files is not None:
        document["files"] = files
    if scope is not None:
        document["scope_file"] = scope
    (gate / "pytest.json").write_text(json.dumps(document), encoding="utf-8")


def _scope(root: Path, name: str, lines) -> str:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_record_without_a_scope_file_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "190752", ["tests/test_a.py"])
    assert arm(tmp_path) == []


def test_a_record_without_a_files_list_is_silent(tmp_path: Path) -> None:
    scope = _scope(tmp_path, "scope.txt", ["tests/test_a.py"])
    _record(tmp_path, "190752", None, scope)
    assert arm(tmp_path) == []


def test_a_missing_scope_file_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "190752", ["tests/test_a.py"], str(tmp_path / "gone.txt"))
    assert arm(tmp_path) == []


def test_the_same_set_is_silent(tmp_path: Path) -> None:
    scope = _scope(tmp_path, "scope.txt", ["tests/test_a.py", "tests/test_b.py"])
    _record(tmp_path, "190752", ["tests/test_a.py", "tests/test_b.py"], scope)
    assert arm(tmp_path) == []


def test_a_different_order_is_silent(tmp_path: Path) -> None:
    scope = _scope(tmp_path, "scope.txt", ["tests/test_b.py", "tests/test_a.py"])
    _record(tmp_path, "190752", ["tests/test_a.py", "tests/test_b.py"], scope)
    assert arm(tmp_path) == []


def test_a_relative_scope_path_resolves_against_the_tree(tmp_path: Path) -> None:
    _scope(tmp_path, "benchmarks/scope.txt", ["tests/test_a.py"])
    _record(tmp_path, "190752", ["tests/test_a.py"], "benchmarks/scope.txt")
    assert arm(tmp_path) == []


def test_a_truncated_list_is_reported(tmp_path: Path) -> None:
    scope = _scope(tmp_path, "scope.txt", ["tests/test_a.py", "tests/test_b.py"])
    _record(tmp_path, "190752", ["tests/test_a.py"], scope)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/190752/pytest.json" in rows[0]
    assert "test_b.py" in rows[0]


def test_a_superset_list_is_reported(tmp_path: Path) -> None:
    scope = _scope(tmp_path, "scope.txt", ["tests/test_a.py"])
    _record(tmp_path, "190752", ["tests/test_a.py", "tests/test_extra.py"], scope)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "test_extra.py" in rows[0]


def test_a_disjoint_list_is_reported(tmp_path: Path) -> None:
    scope = _scope(tmp_path, "scope.txt", ["tests/test_a.py"])
    _record(tmp_path, "190752", ["tests/test_z.py"], scope)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "test_z.py" in rows[0] and "test_a.py" in rows[0]


def test_the_same_path_spelled_differently_agrees(tmp_path: Path) -> None:
    scope = _scope(tmp_path, "scope.txt", ["tests/test_a.py"])
    _record(tmp_path, "190752", ["./tests/test_a.py"], scope)
    assert arm(tmp_path) == []


def test_a_blank_line_in_the_scope_file_is_ignored(tmp_path: Path) -> None:
    scope = _scope(tmp_path, "scope.txt", ["tests/test_a.py", "", "   "])
    _record(tmp_path, "190752", ["tests/test_a.py"], scope)
    assert arm(tmp_path) == []


def test_a_non_string_entry_on_either_side_is_ignored(tmp_path: Path) -> None:
    scope = _scope(tmp_path, "scope.txt", ["tests/test_a.py"])
    _record(tmp_path, "190752", [12, "tests/test_a.py"], scope)
    assert arm(tmp_path) == []


def test_a_malformed_record_is_skipped(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "190752"
    gate.mkdir(parents=True)
    (gate / "pytest.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_run_is_reported_separately(tmp_path: Path) -> None:
    scope_a = _scope(tmp_path, "a.txt", ["tests/test_a.py"])
    scope_b = _scope(tmp_path, "b.txt", ["tests/test_b.py"])
    _record(tmp_path, "190752", ["tests/test_z.py"], scope_a)
    _record(tmp_path, "190753", ["tests/test_y.py"], scope_b)
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("190752" in row for row in rows)
    assert any("190753" in row for row in rows)


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_pytest_scope_file_agreement_unbound(root)" in text
    assert "bad_pytest_scope_file_agreement" in text
    assert arm(root) == []

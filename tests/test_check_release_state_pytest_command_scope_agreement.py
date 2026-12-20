"""Tests for the pytest command/scope agreement arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _pytest_command_scope_agreement_unbound as arm  # noqa: E402


def _record(root: Path, run: str, command=None, scope=None) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document: dict = {"run_id": run}
    if command is not None:
        document["command"] = command
    if scope is not None:
        document["scope_file"] = scope
    (gate / "pytest.json").write_text(json.dumps(document), encoding="utf-8")


def _agreeing(root: Path, run: str = "194703", scope: str = "/tmp/scope194703.txt") -> None:
    _record(root, run, "python -m pytest -q $(cat " + scope + ")", scope)


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_record_without_a_scope_file_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "194703", "python -m pytest -q $(cat /tmp/scope.txt)")
    assert arm(tmp_path) == []


def test_a_record_without_a_command_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "194703", None, "/tmp/scope.txt")
    assert arm(tmp_path) == []


def test_a_command_that_expands_no_list_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "194703", "python -m pytest -q tests/test_a.py", "/tmp/scope.txt")
    assert arm(tmp_path) == []


def test_a_matching_pair_is_silent(tmp_path: Path) -> None:
    _agreeing(tmp_path)
    assert arm(tmp_path) == []


def test_a_leading_dot_slash_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "194703", "python -m pytest -q $(cat ./scope.txt)", "./scope.txt")
    assert arm(tmp_path) == []


def test_a_different_scope_file_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "194703", "python -m pytest -q $(cat /tmp/a.txt)", "/tmp/b.txt")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "194703" in rows[0]
    assert "/tmp/a.txt" in rows[0]
    assert "/tmp/b.txt" in rows[0]


def test_a_different_suffix_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "194703", "python -m pytest -q $(cat /tmp/scope194702.txt)", "/tmp/scope194703.txt")
    assert len(arm(tmp_path)) == 1


def test_a_whitespace_padded_scope_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "194703", "python -m pytest -q $(cat /tmp/scope.txt)", "  /tmp/scope.txt  ")
    assert arm(tmp_path) == []


def test_a_non_string_command_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "194703", 42, "/tmp/scope.txt")
    assert arm(tmp_path) == []


def test_a_non_string_scope_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "194703", "python -m pytest -q $(cat /tmp/scope.txt)", 42)
    assert arm(tmp_path) == []


def test_an_empty_scope_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "194703", "python -m pytest -q $(cat /tmp/scope.txt)", "   ")
    assert arm(tmp_path) == []


def test_two_expansions_read_the_first(tmp_path: Path) -> None:
    _record(
        tmp_path,
        "194703",
        "python -m pytest -q $(cat /tmp/a.txt) && python -m pytest -q $(cat /tmp/b.txt)",
        "/tmp/a.txt",
    )
    assert arm(tmp_path) == []


def test_each_run_is_reported_separately(tmp_path: Path) -> None:
    _record(tmp_path, "194703", "python -m pytest -q $(cat /tmp/a.txt)", "/tmp/b.txt")
    _record(tmp_path, "194704", "python -m pytest -q $(cat /tmp/c.txt)", "/tmp/d.txt")
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("194703" in row for row in rows)
    assert any("194704" in row for row in rows)


def test_an_agreeing_run_does_not_hide_a_disagreeing_one(tmp_path: Path) -> None:
    _agreeing(tmp_path, "194703")
    _record(tmp_path, "194704", "python -m pytest -q $(cat /tmp/a.txt)", "/tmp/b.txt")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "194704" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_pytest_command_scope_agreement_unbound(root)" in text
    assert "bad_pytest_command_scope_agreement" in text
    assert arm(root) == []

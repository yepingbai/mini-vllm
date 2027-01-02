"""Tests for the pytest command shape arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _pytest_command_runs_pytest_or_says_it_did_not_unbound as arm,
)


def _receipt(root: Path, run: str, payload) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pytest.json").write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_receipt_without_a_command_is_ignored(tmp_path: Path) -> None:
    _receipt(tmp_path, "144814", {"files": 288})
    assert arm(tmp_path) == []


def test_a_blank_command_is_ignored(tmp_path: Path) -> None:
    _receipt(tmp_path, "144814", {"command": "   "})
    assert arm(tmp_path) == []


def test_a_command_that_is_not_a_string_is_ignored(tmp_path: Path) -> None:
    _receipt(tmp_path, "144814", {"command": ["pytest"]})
    assert arm(tmp_path) == []


def test_a_pytest_command_is_silent(tmp_path: Path) -> None:
    _receipt(tmp_path, "144814",
             {"command": "python -m pytest -q -p no:cacheprovider $(cat /tmp/scope144814.txt)"})
    assert arm(tmp_path) == []


def test_a_not_run_note_is_silent(tmp_path: Path) -> None:
    _receipt(tmp_path, "144814", {"command": "not run: no file changed this cycle"})
    assert arm(tmp_path) == []


def test_a_capitalised_not_run_note_is_silent(tmp_path: Path) -> None:
    _receipt(tmp_path, "144814", {"command": "Not run: nothing to measure"})
    assert arm(tmp_path) == []


def test_another_program_is_one_finding(tmp_path: Path) -> None:
    _receipt(tmp_path, "144814", {"command": "bash scripts/probe.sh"})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "144814" in bad[0]


def test_the_finding_quotes_the_command(tmp_path: Path) -> None:
    _receipt(tmp_path, "144814", {"command": "ls -la tests/"})
    assert "ls -la tests/" in arm(tmp_path)[0]


def test_one_stray_command_beside_pytest_runs_is_one_finding(tmp_path: Path) -> None:
    _receipt(tmp_path, "144814", {"command": "python -m pytest -q $(cat /tmp/scope144814.txt)"})
    _receipt(tmp_path, "144900", {"command": "bash probe.sh"})
    _receipt(tmp_path, "145000", {"command": "not run: nothing changed"})
    assert len(arm(tmp_path)) == 1


def test_a_list_shaped_receipt_is_refused_by_the_reader(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "144814"
    folder.mkdir(parents=True)
    (folder / "pytest.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_leading_space_does_not_hide_a_not_run_note(tmp_path: Path) -> None:
    _receipt(tmp_path, "144814", {"command": "  not run: no code changed"})
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_pytest_command_runs_pytest_or_says_it_did_not_unbound(root)" in text
    assert "bad_pytest_command_runs_pytest_or_says_it_did_not" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "records a command that is neither a pytest run nor a not-run note" in text

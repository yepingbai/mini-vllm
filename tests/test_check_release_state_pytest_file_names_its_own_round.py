"""Tests for the pytest receipt self-naming arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _pytest_file_names_its_own_round_unbound as arm  # noqa: E402


def _receipt(root: Path, run: str, payload) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pytest.json").write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_receipt_without_a_run_id_is_ignored(tmp_path: Path) -> None:
    _receipt(tmp_path, "143340", {"files": 287})
    assert arm(tmp_path) == []


def test_a_numeric_run_id_is_ignored(tmp_path: Path) -> None:
    _receipt(tmp_path, "143340", {"run_id": 2})
    assert arm(tmp_path) == []


def test_a_blank_run_id_is_ignored(tmp_path: Path) -> None:
    _receipt(tmp_path, "143340", {"run_id": "   "})
    assert arm(tmp_path) == []


def test_a_receipt_naming_its_own_round_is_silent(tmp_path: Path) -> None:
    _receipt(tmp_path, "143340", {"run_id": "143340"})
    assert arm(tmp_path) == []


def test_another_rounds_receipt_is_one_finding(tmp_path: Path) -> None:
    _receipt(tmp_path, "143340", {"run_id": "141915"})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "141915" in bad[0]


def test_the_finding_names_the_directory(tmp_path: Path) -> None:
    _receipt(tmp_path, "143340", {"run_id": "141915"})
    assert "143340" in arm(tmp_path)[0]


def test_one_broken_receipt_beside_agreeing_ones_is_one_finding(tmp_path: Path) -> None:
    _receipt(tmp_path, "143340", {"run_id": "143340"})
    _receipt(tmp_path, "143400", {"run_id": "141915"})
    _receipt(tmp_path, "143500", {"run_id": "143500"})
    assert len(arm(tmp_path)) == 1


def test_a_directory_with_no_receipt_is_not_judged(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "gates" / "143340").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_list_shaped_receipt_is_refused_by_the_reader(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "143340"
    folder.mkdir(parents=True)
    (folder / "pytest.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_suffixed_round_is_its_own_name(tmp_path: Path) -> None:
    _receipt(tmp_path, "143340-r2", {"run_id": "143340-r2"})
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_pytest_file_names_its_own_round_unbound(root)" in text
    assert "bad_pytest_file_names_its_own_round" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate receipt names a round it does not sit in" in text

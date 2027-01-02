"""Tests for the artifact cycle and run id name the same round arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _artifact_cycle_and_run_id_name_the_same_round_unbound as arm  # noqa: E402


def _artifact(root: Path, run: str, name: str, payload) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_directory_with_no_records_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "gates" / "100609").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_record_carrying_only_a_run_id_is_ignored(tmp_path: Path) -> None:
    _artifact(tmp_path, "100609", "no_gate.json", {"run_id": "100609"})
    assert arm(tmp_path) == []


def test_a_record_carrying_only_a_cycle_is_ignored(tmp_path: Path) -> None:
    _artifact(tmp_path, "100609", "no_gate.json", {"cycle": "100609"})
    assert arm(tmp_path) == []


def test_a_blank_cycle_is_ignored(tmp_path: Path) -> None:
    _artifact(tmp_path, "100609", "no_gate.json", {"run_id": "100609", "cycle": "   "})
    assert arm(tmp_path) == []


def test_a_non_string_run_id_is_ignored(tmp_path: Path) -> None:
    _artifact(tmp_path, "100609", "no_gate.json", {"run_id": 100609, "cycle": "100609"})
    assert arm(tmp_path) == []


def test_a_list_shaped_record_is_ignored(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "100609"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_agreeing_fields_are_silent(tmp_path: Path) -> None:
    _artifact(tmp_path, "100609", "no_gate.json", {"run_id": "100609", "cycle": "100609"})
    assert arm(tmp_path) == []


def test_surrounding_space_is_not_a_difference(tmp_path: Path) -> None:
    _artifact(tmp_path, "100609", "no_gate.json", {"run_id": " 100609 ", "cycle": "100609"})
    assert arm(tmp_path) == []


def test_a_pytest_record_is_read_too(tmp_path: Path) -> None:
    _artifact(tmp_path, "100609", "pytest.json", {"run_id": "100609", "cycle": "100608"})
    assert len(arm(tmp_path)) == 1


def test_a_gate_verdict_is_read_too(tmp_path: Path) -> None:
    _artifact(tmp_path, "100609", "gate.json", {"run_id": "100609", "cycle": "100608"})
    assert len(arm(tmp_path)) == 1


def test_a_record_naming_two_rounds_is_reported(tmp_path: Path) -> None:
    _artifact(tmp_path, "100609", "no_gate.json", {"run_id": "100609", "cycle": "100608"})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "100609" in bad[0] and "100608" in bad[0]


def test_one_bad_record_among_good_ones_is_one_finding(tmp_path: Path) -> None:
    _artifact(tmp_path, "100609", "no_gate.json", {"run_id": "100609", "cycle": "100609"})
    _artifact(tmp_path, "100609", "pytest.json", {"run_id": "100609", "cycle": "100609"})
    _artifact(tmp_path, "100610", "pytest.json", {"run_id": "100610", "cycle": "100609"})
    assert len(arm(tmp_path)) == 1


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_artifact_cycle_and_run_id_name_the_same_round_unbound(root)" in text
    assert "bad_artifact_cycle_and_run_id_name_the_same_round" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "an artifact names itself as two different rounds" in text

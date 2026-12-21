"""Tests for the timing-proof identity arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _timing_proof_is_filed_under_the_round_it_names_unbound as arm,
)


def _write(root: Path, proof: object, name: str = "010101") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "timed_path_proof.json").write_text(json.dumps(proof), encoding="utf-8")


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_proof_naming_its_own_run_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"run_id": "010101", "measured": False})
    assert arm(tmp_path) == []


def test_a_proof_naming_its_own_cycle_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"cycle": "010101", "measured": True})
    assert arm(tmp_path) == []


def test_a_run_id_pointing_at_another_round_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"run_id": "020202"})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101" in rows[0]
    assert "020202" in rows[0]


def test_a_cycle_pointing_at_another_round_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"cycle": "010102"})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "cycle=010102" in rows[0]


def test_a_variant_directory_is_its_own_name(tmp_path: Path) -> None:
    _write(tmp_path, {"run_id": "010101"}, name="010101-r2")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101-r2" in rows[0]


def test_a_variant_that_names_itself_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"run_id": "010101-r2"}, name="010101-r2")
    assert arm(tmp_path) == []


def test_a_proof_without_a_stamp_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"measured": False, "note": "no gate this round"})
    assert arm(tmp_path) == []


def test_an_empty_stamp_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"run_id": "   ", "cycle": ""})
    assert arm(tmp_path) == []


def test_a_stamp_that_is_not_a_string_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"run_id": 10101, "cycle": None})
    assert arm(tmp_path) == []


def test_a_proof_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, ["010101"])
    assert arm(tmp_path) == []


def test_surrounding_space_is_not_a_different_round(tmp_path: Path) -> None:
    _write(tmp_path, {"run_id": " 010101 "})
    assert arm(tmp_path) == []


def test_each_proof_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, {"run_id": "010101"})
    _write(tmp_path, {"run_id": "099999"}, name="010102")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010102" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_timing_proof_is_filed_under_the_round_it_names_unbound(root)" in text
    assert "bad_timing_proof_is_filed_under_the_round_it_names" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "names a round other than the one it is filed under" in text

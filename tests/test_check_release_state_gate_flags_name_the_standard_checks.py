"""Tests for the gate-flags vocabulary arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import GATES, _gate_flags_name_the_standard_checks_unbound as arm  # noqa: E402


def _ledger(root: Path, name: str, doc) -> None:
    folder = root / "benchmarks" / "ledger"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")


def _square(**overrides):
    flags = {name: None for name in GATES}
    flags.update(overrides)
    return flags


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_ledger_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_row_without_gates_is_silent(tmp_path: Path) -> None:
    _ledger(tmp_path, "063134", {"run_id": "063134"})
    assert arm(tmp_path) == []


def test_a_square_that_records_nothing_is_silent(tmp_path: Path) -> None:
    _ledger(tmp_path, "063134", {"run_id": "063134", "gates": {}})
    _ledger(tmp_path, "063135", {"run_id": "063135", "gates": ["G0_scope"]})
    assert arm(tmp_path) == []


def test_the_standard_seven_empty_squares_are_silent(tmp_path: Path) -> None:
    _ledger(tmp_path, "063134", {"run_id": "063134", "gates": _square()})
    assert arm(tmp_path) == []


def test_the_standard_seven_filled_booleans_are_silent(tmp_path: Path) -> None:
    _ledger(tmp_path, "063134", {"run_id": "063134", "gates": {name: True for name in GATES}})
    assert arm(tmp_path) == []


def test_a_false_square_is_silent(tmp_path: Path) -> None:
    _ledger(tmp_path, "063134", {"run_id": "063134", "gates": _square(G2_accuracy=False)})
    assert arm(tmp_path) == []


def test_a_renamed_check_is_reported(tmp_path: Path) -> None:
    flags = _square()
    flags.pop("G2_accuracy")
    flags["G2_acc"] = True
    _ledger(tmp_path, "063134", {"run_id": "063134", "gates": flags})
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert "G2_acc" in bad[0]
    assert "missing" in bad[1]
    assert "G2_accuracy" in bad[1]


def test_a_dropped_check_is_reported(tmp_path: Path) -> None:
    flags = _square()
    flags.pop("G6_merge")
    _ledger(tmp_path, "063134", {"run_id": "063134", "gates": flags})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "G6_merge" in bad[0]
    assert "missing" in bad[0]


def test_an_extra_check_is_reported(tmp_path: Path) -> None:
    flags = _square()
    flags["G7_extra"] = True
    _ledger(tmp_path, "063134", {"run_id": "063134", "gates": flags})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "G7_extra" in bad[0]
    assert "beside the standard seven" in bad[0]


def test_a_string_verdict_is_reported(tmp_path: Path) -> None:
    _ledger(tmp_path, "063134", {"run_id": "063134", "gates": _square(G3_performance="true")})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "neither a verdict" in bad[0]


def test_a_zero_verdict_is_reported(tmp_path: Path) -> None:
    _ledger(tmp_path, "063134", {"run_id": "063134", "gates": _square(G1_tests=0)})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "G1_tests" in bad[0]


def test_the_row_name_comes_from_the_file_stem_when_run_id_is_absent(tmp_path: Path) -> None:
    flags = _square()
    flags["G7_extra"] = True
    _ledger(tmp_path, "063134", {"gates": flags})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert bad[0].startswith("063134:")


def test_an_unreadable_ledger_file_is_ignored(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "ledger"
    folder.mkdir(parents=True)
    (folder / "063134.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_list_shaped_ledger_file_is_not_a_row(tmp_path: Path) -> None:
    _ledger(tmp_path, "batch", [{"run_id": "063134", "gates": {"G7_extra": True}}])
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_flags_name_the_standard_checks_unbound(root)" in text
    assert "bad_gate_flags_name_the_standard_checks" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a row's gates is not the standard seven checks" in text

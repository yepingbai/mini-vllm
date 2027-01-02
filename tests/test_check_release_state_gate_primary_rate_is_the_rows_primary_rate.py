"""Tests for the gate-primary-rate-is-the-rows-primary-rate arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_primary_rate_is_the_rows_primary_rate_unbound as arm,
)


def _write(
    root: Path,
    printed: object = 12.5,
    recorded: object = 12.5,
    name: str = "010101",
    row: bool = True,
) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": {"decode_b1": {"baseline": {"primary_tok_s": printed}}}}),
        encoding="utf-8",
    )
    if not row:
        return
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{name}.json").write_text(
        json.dumps({"metrics": {"decode_b1": {"baseline": {"primary_tok_s": recorded}}}}),
        encoding="utf-8",
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_row_that_files_the_gates_rate_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_rate_that_differs_in_the_last_place_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, printed=12.5, recorded=12.50000001)
    assert arm(tmp_path) == []


def test_a_different_rate_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, printed=12.5, recorded=9.25)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/010101/comparison.json" in rows[0]
    assert "decode_b1.baseline primary_tok_s 12.5 but its ledger row files 9.25" in rows[0]


def test_a_zero_rate_row_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, recorded=0)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "files 0" in rows[0]


def test_every_offending_side_is_reported(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "020202"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps(
            {
                "metrics": {
                    "decode_b8": {
                        "baseline": {"primary_tok_s": 1.0},
                        "candidate": {"primary_tok_s": 2.0},
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "020202.json").write_text(
        json.dumps(
            {
                "metrics": {
                    "decode_b8": {
                        "baseline": {"primary_tok_s": 7.0},
                        "candidate": {"primary_tok_s": 8.0},
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    assert len(arm(tmp_path)) == 2


def test_every_offending_gate_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, recorded=1.0, name="030303")
    _write(tmp_path, recorded=2.0, name="040404")
    assert len(arm(tmp_path)) == 2


def test_a_gate_without_a_ledger_row_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, recorded=1.0, row=False)
    assert arm(tmp_path) == []


def test_a_gate_with_no_metrics_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "050505"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"config": {}}), encoding="utf-8")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "050505.json").write_text(
        json.dumps({"metrics": {"decode_b1": {"baseline": {"primary_tok_s": 1.0}}}}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_row_with_no_metrics_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "060606"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": {"decode_b1": {"baseline": {"primary_tok_s": 1.0}}}}),
        encoding="utf-8",
    )
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "060606.json").write_text(json.dumps({"metrics": None}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_case_the_row_does_not_hold_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "070707"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": {"prefill_512": {"baseline": {"primary_tok_s": 1.0}}}}),
        encoding="utf-8",
    )
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "070707.json").write_text(
        json.dumps({"metrics": {"decode_b1": {"baseline": {"primary_tok_s": 9.0}}}}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_side_the_row_does_not_hold_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "080808"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"metrics": {"decode_b1": {"baseline": {"primary_tok_s": 1.0}}}}),
        encoding="utf-8",
    )
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "080808.json").write_text(
        json.dumps({"metrics": {"decode_b1": {"candidate": {"primary_tok_s": 9.0}}}}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_gate_rate_that_is_text_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, printed="12.5")
    assert arm(tmp_path) == []


def test_a_row_rate_that_is_text_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, recorded="12.5")
    assert arm(tmp_path) == []


def test_a_boolean_gate_rate_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, printed=True)
    assert arm(tmp_path) == []


def test_a_boolean_row_rate_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, recorded=False)
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "090909"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "101010"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_primary_rate_is_the_rows_primary_rate_unbound(root)" in text
    assert "bad_gate_primary_rate_is_the_rows_primary_rate" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "primary throughput is not the throughput its ledger row files" in text

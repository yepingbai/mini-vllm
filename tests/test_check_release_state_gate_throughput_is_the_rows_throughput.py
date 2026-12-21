"""Tests for the gate-throughput-is-the-rows-throughput arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_throughput_is_the_rows_throughput_unbound as arm,
)


def _write(
    root: Path,
    measured: object = 41.5,
    published: object = 41.5,
    name: str = "010101",
    case: str = "decode_b8",
    side: str = "baseline",
    row: bool = True,
) -> None:
    gates = root / "benchmarks" / "results" / "gates" / name
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "comparison.json").write_text(
        json.dumps({"metrics": {case: {side: {"out_tok_s": measured}}}}),
        encoding="utf-8",
    )
    if not row:
        return
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{name}.json").write_text(
        json.dumps({"metrics": {case: {side: {"out_tok_s": published}}}}),
        encoding="utf-8",
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_matching_rates_are_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_rate_that_differs_only_in_the_last_place_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, measured=41.5, published=41.5000000000001)
    assert arm(tmp_path) == []


def test_a_different_rate_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, measured=41.5, published=40.0)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/010101/comparison.json" in rows[0]
    assert "decode_b8.baseline" in rows[0]
    assert "it measured out_tok_s 41.5 but its ledger row publishes 40.0" in rows[0]


def test_the_candidate_side_is_read(tmp_path: Path) -> None:
    _write(tmp_path, side="candidate", published=1.0)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "decode_b8.candidate" in rows[0]


def test_every_case_is_read(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "020202"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps(
            {
                "metrics": {
                    "decode_b1": {"baseline": {"out_tok_s": 10.0}},
                    "decode_b8": {"baseline": {"out_tok_s": 40.0}},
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
                    "decode_b1": {"baseline": {"out_tok_s": 10.0}},
                    "decode_b8": {"baseline": {"out_tok_s": 41.0}},
                }
            }
        ),
        encoding="utf-8",
    )
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "decode_b8.baseline" in rows[0]


def test_every_offending_gate_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, published=1.0, name="010101")
    _write(tmp_path, published=2.0, name="020202")
    assert len(arm(tmp_path)) == 2


def test_a_gate_without_a_ledger_row_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, published=1.0, row=False)
    assert arm(tmp_path) == []


def test_a_row_without_metrics_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, published=1.0)
    (tmp_path / "benchmarks" / "ledger" / "010101.json").write_text(
        json.dumps({"perf_index": None}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_gate_without_metrics_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "030303"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"config": {}}), encoding="utf-8")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "030303.json").write_text(
        json.dumps({"metrics": {"decode_b8": {"baseline": {"out_tok_s": 1.0}}}}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_case_the_row_does_not_hold_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, published=1.0)
    (tmp_path / "benchmarks" / "ledger" / "010101.json").write_text(
        json.dumps({"metrics": {"prefill_512": {"baseline": {"out_tok_s": 1.0}}}}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_side_the_row_does_not_hold_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, published=1.0)
    (tmp_path / "benchmarks" / "ledger" / "010101.json").write_text(
        json.dumps({"metrics": {"decode_b8": {"candidate": {"out_tok_s": 1.0}}}}),
        encoding="utf-8",
    )
    assert arm(tmp_path) == []


def test_a_missing_row_rate_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    (tmp_path / "benchmarks" / "ledger" / "010101.json").write_text(
        json.dumps({"metrics": {"decode_b8": {"baseline": {}}}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_row_rate_that_is_text_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, published="41.5")
    assert arm(tmp_path) == []


def test_a_boolean_rate_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, published=True)
    assert arm(tmp_path) == []


def test_a_boolean_gate_rate_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, measured=False)
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "040404"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "050505"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_throughput_is_the_rows_throughput_unbound(root)" in text
    assert "bad_gate_throughput_is_the_rows_throughput" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "throughput is not the throughput its ledger row files" in text

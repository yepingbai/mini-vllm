"""Tests for the gate accuracy arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_accuracy_is_the_artifact_it_carries_unbound as arm,
)

MODEL = "f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b"
GOLDEN = "654aaf2a236d93e461ad4c350047d82c183f5da370e0ec1750d4c4368fd03f85"


def _block(**over: object) -> dict:
    base = {
        "mode": "exact",
        "exact": 12,
        "total": 12,
        "token_agreement": 1.0,
        "passed": True,
        "model_sha256": MODEL,
        "golden_sha256": GOLDEN,
        "invalid_token_ids": [],
    }
    base.update(over)
    return base


def _write(
    root: Path,
    run: str = "010101",
    carried: object = None,
    recorded: object = None,
    artifact: bool = True,
) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    held = _block() if carried is None else carried
    real = _block() if recorded is None else recorded
    (gates / "comparison.json").write_text(
        json.dumps({"run_id": run, "accuracy": held}), encoding="utf-8"
    )
    if artifact:
        (gates / "accuracy.json").write_text(json.dumps(real), encoding="utf-8")


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_artifact_the_gate_carries_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_an_exact_count_the_artifact_does_not_record_is_reported(
    tmp_path: Path,
) -> None:
    _write(tmp_path, carried=_block(exact=11))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "exact" in rows[0]
    assert "010101" in rows[0]


def test_a_total_the_artifact_does_not_record_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, carried=_block(total=8))
    assert len(arm(tmp_path)) == 1


def test_a_mode_the_artifact_does_not_record_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, carried=_block(mode="prefix"))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "mode" in rows[0]


def test_a_passed_flag_the_artifact_does_not_record_is_reported(
    tmp_path: Path,
) -> None:
    _write(tmp_path, carried=_block(passed=False))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "passed" in rows[0]


def test_a_golden_hash_the_artifact_does_not_record_is_reported(
    tmp_path: Path,
) -> None:
    _write(tmp_path, carried=_block(golden_sha256="0" * 64))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "golden_sha256" in rows[0]


def test_a_model_hash_the_artifact_does_not_record_is_reported(
    tmp_path: Path,
) -> None:
    _write(tmp_path, carried=_block(model_sha256="1" * 64))
    assert len(arm(tmp_path)) == 1


def test_a_token_agreement_the_artifact_does_not_record_is_reported(
    tmp_path: Path,
) -> None:
    _write(tmp_path, carried=_block(token_agreement=0.75))
    assert len(arm(tmp_path)) == 1


def test_invalid_token_ids_the_artifact_does_not_record_is_reported(
    tmp_path: Path,
) -> None:
    _write(tmp_path, carried=_block(invalid_token_ids=[7]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "invalid_token_ids" in rows[0]


def test_several_differences_are_named_together(tmp_path: Path) -> None:
    _write(tmp_path, carried=_block(exact=11, passed=False))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "exact" in rows[0] and "passed" in rows[0]


def test_a_timestamp_the_artifact_dates_differently_is_out_of_scope(
    tmp_path: Path,
) -> None:
    _write(tmp_path, carried=_block(), recorded=_block())
    gates = tmp_path / "benchmarks" / "results" / "gates" / "010101"
    held = json.loads((gates / "comparison.json").read_text(encoding="utf-8"))
    held["accuracy"]["started_at"] = "2026-12-01T23:27:48+0800"
    held["accuracy"]["duration_s"] = 11.0
    (gates / "comparison.json").write_text(json.dumps(held), encoding="utf-8")
    real = json.loads((gates / "accuracy.json").read_text(encoding="utf-8"))
    real["started_at"] = "2026-12-01T23:28:44+0800"
    real["duration_s"] = 11.1
    (gates / "accuracy.json").write_text(json.dumps(real), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_gate_without_an_embedded_block_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, carried={})
    assert arm(tmp_path) == []


def test_a_gate_without_the_standalone_artifact_is_out_of_scope(
    tmp_path: Path,
) -> None:
    _write(tmp_path, artifact=False)
    assert arm(tmp_path) == []


def test_an_artifact_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path)
    (tmp_path / "benchmarks" / "results" / "gates" / "010101"
     / "accuracy.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_artifact_that_is_not_a_mapping_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path)
    (tmp_path / "benchmarks" / "results" / "gates" / "010101"
     / "accuracy.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_comparison_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path)
    (tmp_path / "benchmarks" / "results" / "gates" / "010101"
     / "comparison.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_gate_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, run="010101")
    _write(tmp_path, run="010102", carried=_block(exact=10))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010102" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_accuracy_is_the_artifact_it_carries_unbound(root)" in text
    assert "bad_gate_accuracy_is_the_artifact_it_carries" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate carries an accuracy block its own artifact does not record" in text

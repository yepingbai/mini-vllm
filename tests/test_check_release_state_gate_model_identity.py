"""Tests for the gate model identity arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_model_identity_unbound as arm  # noqa: E402


def _gate(root: Path, run: str, measured, certified) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document = {"run_id": run}
    document.update(measured)
    if certified is not None:
        document["accuracy"] = certified
    (gate / "comparison.json").write_text(json.dumps(document), encoding="utf-8")
    return root


def _half(path: str = "/models/Qwen3-0.6B", sha: str = "a" * 64) -> dict:
    return {"model": path, "model_sha256": sha}


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_one_engine_in_both_halves_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "152953", _half(), _half())
    assert arm(tmp_path) == []


def test_a_different_timed_path_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "152953", _half(), _half("/models/other"))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/152953/comparison.json" in rows[0]
    assert "/models/Qwen3-0.6B" in rows[0]
    assert "/models/other" in rows[0]


def test_a_different_certified_hash_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "152953", _half(), _half(sha="b" * 64))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "accuracy block certifies" in rows[0]


def test_both_halves_can_differ_at_once(tmp_path: Path) -> None:
    _gate(tmp_path, "152953", _half(), _half("/models/other", "b" * 64))
    assert len(arm(tmp_path)) == 2


def test_a_missing_accuracy_block_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "152953", _half(), None)
    assert arm(tmp_path) == []


def test_a_non_mapping_accuracy_block_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "152953", _half(), [])
    assert arm(tmp_path) == []
    _gate(tmp_path, "152954", _half(), "12/12")
    assert arm(tmp_path) == []


def test_an_absent_perf_path_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "152953", {"model_sha256": "a" * 64}, _half())
    assert arm(tmp_path) == []


def test_an_absent_certified_path_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "152953", _half(), {"model_sha256": "a" * 64})
    assert arm(tmp_path) == []


def test_an_absent_perf_hash_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "152953", {"model": "/models/Qwen3-0.6B"}, _half())
    assert arm(tmp_path) == []


def test_an_absent_certified_hash_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "152953", _half(), {"model": "/models/Qwen3-0.6B"})
    assert arm(tmp_path) == []


def test_non_string_identity_fields_are_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "152953", {"model": 7, "model_sha256": None}, _half())
    assert arm(tmp_path) == []


def test_a_non_mapping_document_is_silent(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "152953"
    gate.mkdir(parents=True)
    (gate / "comparison.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_row_names_the_offending_gate(tmp_path: Path) -> None:
    _gate(tmp_path, "111111", _half(), _half())
    _gate(tmp_path, "222222", _half(sha="c" * 64), _half(sha="d" * 64))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert rows[0].startswith("gates/222222/comparison.json")


def test_an_unreadable_gate_is_silent(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "152953"
    gate.mkdir(parents=True)
    (gate / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []

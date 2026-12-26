"""Tests for the ledger/gate model echo arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _ledger_gate_model_echo_unbound as arm  # noqa: E402


MODEL = "/models/Qwen3-0.6B"
SHA = "a" * 64
OTHER = "/models/Qwen3-8B"
OTHER_SHA = "b" * 64


def _gate(root: Path, run: str, model=MODEL, sha=SHA, accuracy=None) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document: dict = {"run_id": run}
    if model is not None:
        document["model"] = model
    block = dict(accuracy or {})
    if sha is not None:
        block.setdefault("model_sha256", sha)
    if block:
        document["accuracy"] = block
    (gate / "comparison.json").write_text(json.dumps(document), encoding="utf-8")


def _row(root: Path, run: str, model=MODEL, sha=SHA) -> None:
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    row: dict = {"run_id": run}
    block = {}
    if model is not None:
        block["path"] = model
    if sha is not None:
        block["sha256"] = sha
    if block:
        row["model"] = block
    (ledger / f"{run}.json").write_text(json.dumps(row), encoding="utf-8")


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_no_ledger_row_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "170942")
    assert arm(tmp_path) == []


def test_the_echoed_model_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "170942")
    _row(tmp_path, "170942")
    assert arm(tmp_path) == []


def test_a_different_path_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "170942")
    _row(tmp_path, "170942", model=OTHER)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/170942/comparison.json" in rows[0]
    assert MODEL in rows[0] and OTHER in rows[0]


def test_a_different_digest_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "170942")
    _row(tmp_path, "170942", sha=OTHER_SHA)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert OTHER_SHA in rows[0] and SHA in rows[0]


def test_both_disagreements_are_two_rows(tmp_path: Path) -> None:
    _gate(tmp_path, "170942")
    _row(tmp_path, "170942", model=OTHER, sha=OTHER_SHA)
    assert len(arm(tmp_path)) == 2


def test_a_row_without_a_model_block_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "170942")
    _row(tmp_path, "170942", model=None, sha=None)
    assert arm(tmp_path) == []


def test_a_row_missing_the_path_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "170942")
    _row(tmp_path, "170942", model=None)
    assert arm(tmp_path) == []


def test_a_row_missing_the_digest_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "170942")
    _row(tmp_path, "170942", sha=None)
    assert arm(tmp_path) == []


def test_a_gate_missing_its_accuracy_block_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "170942", sha=None)
    _row(tmp_path, "170942", sha=OTHER_SHA)
    assert arm(tmp_path) == []


def test_a_gate_missing_its_model_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "170942", model=None)
    _row(tmp_path, "170942", model=OTHER)
    assert arm(tmp_path) == []


def test_an_empty_row_model_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "170942")
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "170942.json").write_text(json.dumps({"model": {}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_string_echo_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "170942")
    _row(tmp_path, "170942", model=None, sha=None)
    ledger = tmp_path / "benchmarks" / "ledger" / "170942.json"
    document = json.loads(ledger.read_text(encoding="utf-8"))
    document["model"] = {"path": 7, "sha256": ["a" * 64]}
    ledger.write_text(json.dumps(document), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_run_without_a_pair_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "170942")
    _gate(tmp_path, "171500")
    _row(tmp_path, "171500")
    assert arm(tmp_path) == []


def test_one_bad_pair_does_not_hide_another(tmp_path: Path) -> None:
    _gate(tmp_path, "170942")
    _row(tmp_path, "170942", sha=OTHER_SHA)
    _gate(tmp_path, "171500")
    _row(tmp_path, "171500", model=OTHER)
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("170942" in row for row in rows)
    assert any("171500" in row for row in rows)

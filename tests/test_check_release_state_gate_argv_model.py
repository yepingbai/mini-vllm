"""Tests for the gate argv/model arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_argv_model_unbound as arm  # noqa: E402


MODEL = "/models/Qwen3-0.6B"
OTHER = "/models/Qwen3-8B"


def _gate(root: Path, run: str, argv=None, model=MODEL) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document: dict = {"run_id": run}
    if model is not None:
        document["model"] = model
    if argv is not None:
        document["provenance"] = {"argv": argv}
    (gate / "comparison.json").write_text(json.dumps(document), encoding="utf-8")


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_no_provenance_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "172544", argv=None)
    assert arm(tmp_path) == []


def test_the_named_checkpoint_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "172544", ["scripts/run_gate.py", "--model", MODEL])
    assert arm(tmp_path) == []


def test_an_equals_form_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "172544", ["scripts/run_gate.py", f"--model={MODEL}"])
    assert arm(tmp_path) == []


def test_a_different_checkpoint_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "172544", ["scripts/run_gate.py", "--model", OTHER])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/172544/comparison.json" in rows[0]
    assert OTHER in rows[0] and MODEL in rows[0]


def test_a_different_equals_form_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "172544", [f"--model={OTHER}"])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert OTHER in rows[0]


def test_a_command_without_the_flag_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "172544", ["scripts/run_gate.py", "--rounds", "4"])
    assert arm(tmp_path) == []


def test_a_gate_without_a_model_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "172544", ["scripts/run_gate.py", "--model", OTHER], model=None)
    assert arm(tmp_path) == []


def test_an_empty_argv_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "172544", [])
    assert arm(tmp_path) == []


def test_a_string_argv_is_split(tmp_path: Path) -> None:
    _gate(tmp_path, "172544", f"scripts/run_gate.py --model {OTHER}")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert OTHER in rows[0]


def test_a_dangling_flag_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "172544", ["scripts/run_gate.py", "--model"])
    assert arm(tmp_path) == []


def test_a_non_string_value_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "172544", ["scripts/run_gate.py", "--model", 7])
    assert arm(tmp_path) == []


def test_a_non_string_model_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "172544", ["scripts/run_gate.py", "--model", OTHER])
    gate = tmp_path / "benchmarks" / "results" / "gates" / "172544" / "comparison.json"
    document = json.loads(gate.read_text(encoding="utf-8"))
    document["model"] = {"path": OTHER}
    gate.write_text(json.dumps(document), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_last_flag_wins(tmp_path: Path) -> None:
    _gate(tmp_path, "172544", ["--model", OTHER, "--model", MODEL])
    assert arm(tmp_path) == []


def test_one_bad_gate_does_not_hide_another(tmp_path: Path) -> None:
    _gate(tmp_path, "172544", ["--model", OTHER])
    _gate(tmp_path, "173500", ["--model", MODEL])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "172544" in rows[0]

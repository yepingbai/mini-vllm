"""Tests for the arm reading whether a gate-less receipt claims a gate."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path


def _load_checker():
    path = Path(__file__).resolve().parents[1] / "scripts" / "check_release_state.py"
    spec = importlib.util.spec_from_file_location("check_release_state_gate_less", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


arm = getattr(
    _load_checker(),
    "_a_gate_less_round_did_not_burn_a_gate" + "_unbound",
)


def _write(root: Path, run: str, doc: object, name: str = "no_gate.json") -> None:
    gates = root / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    (gates / name).write_text(json.dumps(doc), encoding="utf-8")


def test_false_is_quiet(tmp_path):
    _write(tmp_path, "010101", {"gate_invoked": False})
    assert arm(tmp_path) == []


def test_a_missing_flag_is_not_judged(tmp_path):
    _write(tmp_path, "010101", {"decision": "rejected"})
    assert arm(tmp_path) == []


def test_true_is_reported(tmp_path):
    _write(tmp_path, "010101", {"gate_invoked": True})
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "010101" in problems[0]


def test_the_run_name_is_named(tmp_path):
    _write(tmp_path, "013943", {"gate_invoked": True})
    assert "013943" in arm(tmp_path)[0]


def test_the_message_names_the_flag(tmp_path):
    _write(tmp_path, "010101", {"gate_invoked": True})
    assert "gate_invoked" in arm(tmp_path)[0]


def test_the_message_says_gate_less(tmp_path):
    _write(tmp_path, "010101", {"gate_invoked": True})
    assert "gate-less" in arm(tmp_path)[0]


def test_a_string_false_is_reported(tmp_path):
    _write(tmp_path, "010101", {"gate_invoked": "false"})
    assert len(arm(tmp_path)) == 1


def test_zero_is_reported(tmp_path):
    _write(tmp_path, "010101", {"gate_invoked": 0})
    assert len(arm(tmp_path)) == 1


def test_a_null_is_reported(tmp_path):
    _write(tmp_path, "010101", {"gate_invoked": None})
    assert len(arm(tmp_path)) == 1


def test_a_list_is_reported(tmp_path):
    _write(tmp_path, "010101", {"gate_invoked": []})
    assert len(arm(tmp_path)) == 1


def test_a_dict_is_reported(tmp_path):
    _write(tmp_path, "010101", {"gate_invoked": {}})
    assert len(arm(tmp_path)) == 1


def test_a_bare_list_document_is_not_judged(tmp_path):
    _write(tmp_path, "010101", [{"gate_invoked": True}])
    assert arm(tmp_path) == []


def test_a_string_document_is_not_judged(tmp_path):
    _write(tmp_path, "010101", "not a record")
    assert arm(tmp_path) == []


def test_a_gate_receipt_is_not_judged(tmp_path):
    _write(tmp_path, "010101", {"gate_invoked": True}, name="gate.json")
    assert arm(tmp_path) == []


def test_a_missing_gates_dir_is_quiet(tmp_path):
    assert arm(tmp_path) == []


def test_two_receipts_are_both_reported(tmp_path):
    _write(tmp_path, "010101", {"gate_invoked": True})
    _write(tmp_path, "010102", {"gate_invoked": True})
    assert len(arm(tmp_path)) == 2


def test_one_true_among_quiet_receipts_is_reported(tmp_path):
    _write(tmp_path, "010101", {"gate_invoked": False})
    _write(tmp_path, "010102", {"gate_invoked": True})
    _write(tmp_path, "010103", {"decision": "rejected"})
    problems = arm(tmp_path)
    assert len(problems) == 1 and "010102" in problems[0]


def test_a_receipt_beside_a_gate_receipt_still_judged(tmp_path):
    _write(tmp_path, "010101", {"gate_invoked": True})
    _write(tmp_path, "010101", {"perf_index": 1.02}, name="gate.json")
    assert len(arm(tmp_path)) == 1

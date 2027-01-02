"""Tests for the no-gate flat-index reader in ``check_release_state``.

The arm judged here is ``_no_gate_claim_keeps_the_unmeasured_index_flat_unbound``:
a round that burned no gate must record the unchanged index ``1.0``.
"""

import json
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_checker():
    spec = spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


checker = _load_checker()


def _gates(root):
    return Path(root) / "benchmarks" / "results" / "gates"


def _round(root, name="123456", payload=None, text=None):
    directory = _gates(root) / name
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / "no_gate.json"
    if text is not None:
        target.write_text(text, encoding="utf-8")
    else:
        target.write_text(json.dumps(payload if payload is not None else {}), encoding="utf-8")
    return directory


def test_flat_index_passes(tmp_path):
    _round(tmp_path, payload={"perf_index": 1.0, "decision": "rejected"})
    assert checker._no_gate_claim_keeps_the_unmeasured_index_flat_unbound(tmp_path) == []


def test_integer_one_passes(tmp_path):
    _round(tmp_path, payload={"perf_index": 1})
    assert checker._no_gate_claim_keeps_the_unmeasured_index_flat_unbound(tmp_path) == []


def test_off_unity_index_is_reported(tmp_path):
    _round(tmp_path, name="140000", payload={"perf_index": 0.999997})
    assert checker._no_gate_claim_keeps_the_unmeasured_index_flat_unbound(tmp_path) == [
        "gates/140000/no_gate.json records perf_index 0.999997 for a round that "
        "burned no gate: a no-gate claim keeps the index at 1.0"
    ]


def test_reported_message_names_the_gate(tmp_path):
    _round(tmp_path, name="141500", payload={"perf_index": 1.02})
    bad = checker._no_gate_claim_keeps_the_unmeasured_index_flat_unbound(tmp_path)
    assert len(bad) == 1 and "gates/141500/no_gate.json" in bad[0]


def test_missing_index_is_not_judged(tmp_path):
    _round(tmp_path, payload={"decision": "rejected"})
    assert checker._no_gate_claim_keeps_the_unmeasured_index_flat_unbound(tmp_path) == []


def test_null_index_is_not_judged(tmp_path):
    _round(tmp_path, payload={"perf_index": None})
    assert checker._no_gate_claim_keeps_the_unmeasured_index_flat_unbound(tmp_path) == []


def test_boolean_index_is_not_judged(tmp_path):
    _round(tmp_path, payload={"perf_index": True})
    assert checker._no_gate_claim_keeps_the_unmeasured_index_flat_unbound(tmp_path) == []


def test_string_index_is_not_judged(tmp_path):
    _round(tmp_path, payload={"perf_index": "1.0"})
    assert checker._no_gate_claim_keeps_the_unmeasured_index_flat_unbound(tmp_path) == []


def test_non_mapping_record_is_not_judged(tmp_path):
    _round(tmp_path, text="[1.5]")
    assert checker._no_gate_claim_keeps_the_unmeasured_index_flat_unbound(tmp_path) == []


def test_absent_gates_directory_returns_empty(tmp_path):
    assert checker._no_gate_claim_keeps_the_unmeasured_index_flat_unbound(tmp_path) == []


def test_grandfathered_calibration_round_is_not_reported(tmp_path):
    _round(tmp_path, name="163446", payload={"perf_index": 0.999997235957})
    assert checker._no_gate_claim_keeps_the_unmeasured_index_flat_unbound(tmp_path) == []


def test_grandfathered_second_calibration_round_is_not_reported(tmp_path):
    _round(tmp_path, name="172746", payload={"perf_index": 0.9999946680136543})
    assert checker._no_gate_claim_keeps_the_unmeasured_index_flat_unbound(tmp_path) == []


def test_the_real_archive_still_passes():
    assert checker._no_gate_claim_keeps_the_unmeasured_index_flat_unbound(ROOT) == []

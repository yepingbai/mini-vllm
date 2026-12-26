"""Tests for the embedded golden-case reader in ``check_release_state``.

The arm judged here is
``_gate_embedded_accuracy_cases_are_the_golden_sets_own_unbound``: the cases a
``comparison.json`` embeds must be the questions ``benchmarks/golden/golden.json``
holds.
"""

import copy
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

CASE = {
    "id": "acc-01",
    "prompt": "The capital of France is",
    "expected_token_ids": [12095, 13],
}


def _write(root, case_case=None, cases=None, block=True):
    golden = Path(root) / "benchmarks/golden/golden.json"
    golden.parent.mkdir(parents=True, exist_ok=True)
    golden.write_text(
        json.dumps({"accuracy_cases": [CASE], "perf_cases": []}), encoding="utf-8"
    )
    target = Path(root) / "benchmarks/results/gates/120000/comparison.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {"kind": "gate_comparison"}
    if block:
        payload["accuracy"] = {"cases": cases if cases is not None else [copy.deepcopy(CASE)]}
    target.write_text(json.dumps(payload), encoding="utf-8")


def _arm(root):
    return checker._gate_embedded_accuracy_cases_are_the_golden_sets_own_unbound(root)


def test_the_golden_cases_pass(tmp_path):
    _write(tmp_path)
    assert _arm(tmp_path) == []


def test_a_prompt_the_golden_set_does_not_hold_is_reported(tmp_path):
    case = copy.deepcopy(CASE)
    case["prompt"] = "Something else entirely"
    _write(tmp_path, cases=[case])
    bad = _arm(tmp_path)
    assert len(bad) == 1 and "acc-01" in bad[0] and "prompt" in bad[0]


def test_expected_tokens_the_golden_set_does_not_hold_are_reported(tmp_path):
    case = copy.deepcopy(CASE)
    case["expected_token_ids"] = [1, 2, 3]
    _write(tmp_path, cases=[case])
    bad = _arm(tmp_path)
    assert len(bad) == 1 and "expected tokens" in bad[0]


def test_the_report_names_the_gate(tmp_path):
    case = copy.deepcopy(CASE)
    case["expected_token_ids"] = [9]
    _write(tmp_path, cases=[case])
    bad = _arm(tmp_path)
    assert bad[0].startswith("gates/120000/comparison.json: ")


def test_both_halves_of_one_case_are_reported_together(tmp_path):
    case = copy.deepcopy(CASE)
    case["prompt"] = "Rewritten prompt"
    case["expected_token_ids"] = [7]
    _write(tmp_path, cases=[case])
    bad = _arm(tmp_path)
    assert len(bad) == 1 and "prompt" in bad[0] and "expected tokens" in bad[0]


def test_a_gate_without_an_accuracy_block_is_not_judged(tmp_path):
    _write(tmp_path, block=False)
    assert _arm(tmp_path) == []


def test_a_block_without_cases_is_not_judged(tmp_path):
    _write(tmp_path, cases=[])
    assert _arm(tmp_path) == []


def test_a_case_that_is_not_a_mapping_is_not_judged(tmp_path):
    _write(tmp_path, cases=["acc-01"])
    assert _arm(tmp_path) == []


def test_a_case_with_no_id_is_not_judged(tmp_path):
    _write(tmp_path, cases=[{"prompt": "x", "expected_token_ids": [1]}])
    assert _arm(tmp_path) == []


def test_a_case_naming_an_unknown_id_is_not_judged(tmp_path):
    case = copy.deepcopy(CASE)
    case["id"] = "acc-99"
    _write(tmp_path, cases=[case])
    assert _arm(tmp_path) == []


def test_a_missing_golden_file_is_not_judged(tmp_path):
    target = Path(tmp_path) / "benchmarks/results/gates/120000/comparison.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"accuracy": {"cases": [copy.deepcopy(CASE)]}}),
                      encoding="utf-8")
    assert _arm(tmp_path) == []


def test_the_relation_is_read_from_the_case_not_the_block(tmp_path):
    case = copy.deepcopy(CASE)
    case["actual_token_ids"] = [1, 2]
    _write(tmp_path, cases=[case])
    assert _arm(tmp_path) == []


def test_the_real_archive_still_passes():
    assert _arm(ROOT) == []

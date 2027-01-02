"""Tests for the embedded accuracy reader in ``check_release_state``.

The arm judged here is
``_gate_embedded_accuracy_is_recomputable_from_its_own_tokens_unbound``: the
accuracy block a ``comparison.json`` embeds must be what its own token lists
produce.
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

MATCHING = {
    "mode": "exact",
    "exact": 1,
    "total": 1,
    "token_agreement": 1.0,
    "passed": True,
    "cases": [
        {
            "id": "acc-01",
            "expected_token_ids": [1, 2, 3],
            "actual_token_ids": [1, 2, 3],
            "exact": True,
            "first_mismatch": None,
        }
    ],
}


def _write(root, run, block):
    target = Path(root) / "benchmarks/results/gates" / run / "comparison.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"accuracy": block}), encoding="utf-8")


def _arm(root):
    return checker._gate_embedded_accuracy_is_recomputable_from_its_own_tokens_unbound(root)


def _block(**overrides):
    block = copy.deepcopy(MATCHING)
    block.update(overrides)
    return block


def _case(**overrides):
    block = _block()
    block["cases"][0].update(overrides)
    return block


def test_a_block_that_recomputes_passes(tmp_path):
    _write(tmp_path, "120000", MATCHING)
    assert _arm(tmp_path) == []


def test_a_case_flag_that_contradicts_its_tokens_is_reported(tmp_path):
    _write(tmp_path, "120100", _block(cases=[dict(MATCHING["cases"][0],
                                                 actual_token_ids=[1, 2, 4])]))
    bad = _arm(tmp_path)
    assert len(bad) == 1 and "acc-01" in bad[0]


def test_a_case_that_claims_exact_over_differing_tokens_is_reported(tmp_path):
    _write(tmp_path, "120200", _case(actual_token_ids=[1, 9, 3]))
    bad = _arm(tmp_path)
    assert len(bad) == 1
    assert "marked exact=True" in bad[0]


def test_a_first_mismatch_that_is_not_the_first_difference_is_reported(tmp_path):
    _write(tmp_path, "120300", _case(actual_token_ids=[1, 9, 3], exact=False,
                                     first_mismatch=2))
    bad = _arm(tmp_path)
    assert len(bad) == 1 and "first_mismatch=2" in bad[0]


def test_a_total_that_is_not_the_case_count_is_reported(tmp_path):
    _write(tmp_path, "120400", _block(total=2))
    bad = _arm(tmp_path)
    assert len(bad) == 1 and "total is 2" in bad[0]


def test_an_exact_count_that_is_not_the_matching_cases_is_reported(tmp_path):
    _write(tmp_path, "120500", _block(exact=0))
    bad = _arm(tmp_path)
    assert len(bad) == 1 and "exact is 0" in bad[0]


def test_a_token_agreement_that_is_not_the_shared_positions_is_reported(tmp_path):
    _write(tmp_path, "120600", _block(token_agreement=0.5))
    bad = _arm(tmp_path)
    assert len(bad) == 1 and "token_agreement" in bad[0]


def test_a_passed_flag_that_contradicts_the_cases_is_reported(tmp_path):
    _write(tmp_path, "120700", _block(passed=False))
    bad = _arm(tmp_path)
    assert len(bad) == 1 and "passed is False" in bad[0]


def test_a_block_in_another_mode_is_not_judged(tmp_path):
    _write(tmp_path, "120800", _block(mode="prefix"))
    assert _arm(tmp_path) == []


def test_a_block_without_cases_is_not_judged(tmp_path):
    _write(tmp_path, "120900", _block(cases=[]))
    assert _arm(tmp_path) == []


def test_a_gate_without_an_accuracy_block_is_not_judged(tmp_path):
    target = Path(tmp_path) / "benchmarks/results/gates/121000/comparison.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"kind": "gate_comparison"}), encoding="utf-8")
    assert _arm(tmp_path) == []


def test_a_case_with_tokens_that_are_not_integers_is_not_judged(tmp_path):
    _write(tmp_path, "121100", _case(actual_token_ids=["1", "2", "3"]))
    assert _arm(tmp_path) == []


def test_the_real_archive_still_passes():
    assert _arm(ROOT) == []

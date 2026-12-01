"""Pin the batched arm of the golden accuracy gate.

The gate's sequential arm generates every case on its own, so before this arm
existed the whole accuracy gate ran at batch == 1 and could never see the b>1
attention/runner branch -- the branch a b8 throughput win is bought in.  These
tests pin the comparison contract that arm relies on, and pin that the gate
requires BOTH arms rather than either.

No model is loaded here: ``compare_batched`` is a pure function of one golden
case and one result dict.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

CHECKER = Path(__file__).resolve().parent.parent / "benchmarks" / "check_accuracy.py"


@pytest.fixture(scope="module")
def checker():
    """Import benchmarks/check_accuracy.py without running its main()."""
    argv = sys.argv
    sys.argv = [str(CHECKER), "--model", "unused-in-these-tests", "--out", "unused.json"]
    try:
        spec = importlib.util.spec_from_file_location("_check_accuracy_under_test", CHECKER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.argv = argv
    return module


CASE = {
    "id": "acc-x",
    "prompt": "The capital of France is",
    "prompt_token_ids": [5, 6, 7, 8, 9],
    "expected_token_ids": [12095, 13, 576, 6722],
}


def result(tokens):
    return {"token_ids": tokens}


def test_identical_batched_output_is_exact(checker):
    row = checker.compare_batched(CASE, result([12095, 13, 576, 6722]), 151936)
    assert row["exact"] is True
    assert row["first_mismatch"] is None
    assert row["invalid_token_ids"] == []
    assert row["prompt_len"] == 5


def test_a_single_flipped_token_is_a_mismatch_at_its_index(checker):
    row = checker.compare_batched(CASE, result([12095, 13, 576, 1]), 151936)
    assert row["exact"] is False
    assert row["first_mismatch"] == 3


def test_a_truncated_batched_output_is_a_mismatch(checker):
    row = checker.compare_batched(CASE, result([12095, 13]), 151936)
    assert row["exact"] is False
    assert row["first_mismatch"] == 2


def test_overlong_batched_output_is_a_mismatch(checker):
    row = checker.compare_batched(CASE, result([12095, 13, 576, 6722, 0]), 151936)
    assert row["exact"] is False
    assert row["first_mismatch"] == 4


def test_out_of_vocabulary_token_is_flagged(checker):
    row = checker.compare_batched(CASE, result([12095, 13, 576, 151936]), 151936)
    assert row["invalid_token_ids"] == [151936]


def test_gate_requires_both_arms(checker):
    """A batched-only or sequential-only pass must not be enough."""
    source = CHECKER.read_text()
    assert checker.compare_batched.__name__ == "compare_batched"
    # The gate's verdict must be the conjunction of the two arms.
    assert "passed = sequential_passed and batched_passed" in source
    assert '"batched_passed": batched_passed' in source
    assert 'exc.batched_passed' not in source  # no shadowed copy sneaks in

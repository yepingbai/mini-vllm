"""A passing accuracy block must report full token agreement.

The block states both the verdict the round reached and the fraction of generated
tokens that matched the golden trace.  The gate admits a round only on twelve
exact cases, so a pass is unanimity: the fraction is 1.0 by arithmetic.  Nothing
compared the two.  A pass beside an agreement below 1.0 reports a verdict the
tally under it cannot have produced.

Measured: 257 accuracy blocks state ``passed: true``, and all 257 state the
agreement as the number 1.0.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _artifact(root, run, block, name="no_gate.json"):
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps({"accuracy": block}))


def _row(root, run, block):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps({"accuracy": block}))


def test_a_pass_beside_full_agreement_is_green(tmp_path):
    _artifact(tmp_path, "160000", {"passed": True, "token_agreement": 1.0})
    assert crs._accuracy_pass_token_agreement_unbound(tmp_path) == []


def test_a_pass_beside_partial_agreement_is_red(tmp_path):
    _artifact(tmp_path, "160001", {"passed": True, "token_agreement": 0.9166667})
    bad = crs._accuracy_pass_token_agreement_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("160001/no_gate.json:")


def test_a_row_passing_beside_partial_agreement_is_red(tmp_path):
    _row(tmp_path, "160002", {"passed": True, "token_agreement": 0.5})
    bad = crs._accuracy_pass_token_agreement_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("160002 ledger row:")


def test_the_text_names_the_fraction_and_the_verdict(tmp_path):
    _artifact(tmp_path, "160003", {"passed": True, "token_agreement": 0.25})
    text = crs._accuracy_pass_token_agreement_unbound(tmp_path)[0]
    assert "passed=true" in text and "token_agreement=0.25" in text
    assert "unanimity" in text


def test_a_gate_verdict_is_judged_too(tmp_path):
    _artifact(tmp_path, "160004", {"passed": True, "token_agreement": 0.75}, name="gate.json")
    bad = crs._accuracy_pass_token_agreement_unbound(tmp_path)
    assert len(bad) == 1 and "gate.json" in bad[0]


def test_a_failure_beside_partial_agreement_is_not_judged(tmp_path):
    """A failure is not a claim of unanimity; the fraction is free to be low."""
    _artifact(tmp_path, "160005", {"passed": False, "token_agreement": 0.9})
    assert crs._accuracy_pass_token_agreement_unbound(tmp_path) == []


def test_a_block_without_a_verdict_is_not_judged(tmp_path):
    _artifact(tmp_path, "160006", {"token_agreement": 1.0})
    assert crs._accuracy_pass_token_agreement_unbound(tmp_path) == []


def test_a_block_without_a_fraction_is_not_judged(tmp_path):
    _artifact(tmp_path, "160007", {"passed": True})
    assert crs._accuracy_pass_token_agreement_unbound(tmp_path) == []


def test_a_non_boolean_verdict_is_not_judged(tmp_path):
    _artifact(tmp_path, "160008", {"passed": "yes", "token_agreement": 0.5})
    assert crs._accuracy_pass_token_agreement_unbound(tmp_path) == []


def test_a_boolean_fraction_is_not_a_measurement(tmp_path):
    _artifact(tmp_path, "160009", {"passed": True, "token_agreement": True})
    assert crs._accuracy_pass_token_agreement_unbound(tmp_path) == []


def test_a_spelled_fraction_is_not_a_measurement(tmp_path):
    _artifact(tmp_path, "160010", {"passed": True, "token_agreement": "0.5"})
    assert crs._accuracy_pass_token_agreement_unbound(tmp_path) == []


def test_a_block_that_is_not_a_mapping_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "160011"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text(json.dumps({"accuracy": [True, 0.5]}))
    assert crs._accuracy_pass_token_agreement_unbound(tmp_path) == []


def test_integer_unanimity_is_unanimity(tmp_path):
    _artifact(tmp_path, "160012", {"passed": True, "token_agreement": 1})
    assert crs._accuracy_pass_token_agreement_unbound(tmp_path) == []


def test_the_tolerance_is_float_noise_not_a_disagreement(tmp_path):
    """A float sum can land a hair under one; a tenth cannot."""
    _artifact(tmp_path, "160013", {"passed": True, "token_agreement": 0.9999999999999})
    _artifact(tmp_path, "160014", {"passed": True, "token_agreement": 0.999})
    bad = crs._accuracy_pass_token_agreement_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("160014/")


def test_an_empty_tree_is_green(tmp_path):
    assert crs._accuracy_pass_token_agreement_unbound(tmp_path) == []

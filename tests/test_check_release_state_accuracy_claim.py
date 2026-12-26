"""A row that ticks the accuracy gate must carry the block that gate cleared.

``gates.G2_accuracy`` is the round's own checklist tick.  The ``accuracy`` block
beside it is the evidence.  The arms that read the block bind its numbers to each
other; nothing joined the tick to the block.

Measured: 124 rows tick the gate, and every one states ``exact == total > 0``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _row(root, run, payload):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps(payload))


def test_a_full_block_beside_the_tick_is_green(tmp_path):
    _row(tmp_path, "210000", {"gates": {"G2_accuracy": True}, "accuracy": {"exact": 12, "total": 12}})
    assert crs._accuracy_gate_claim_unbound(tmp_path) == []


def test_a_partial_block_beside_the_tick_is_red(tmp_path):
    _row(tmp_path, "210001", {"gates": {"G2_accuracy": True}, "accuracy": {"exact": 11, "total": 12}})
    bad = crs._accuracy_gate_claim_unbound(tmp_path)
    assert len(bad) == 1 and "11/12" in bad[0]


def test_the_text_names_the_run_and_the_tick(tmp_path):
    _row(tmp_path, "210002", {"gates": {"G2_accuracy": True}, "accuracy": {"exact": 11, "total": 12}})
    text = crs._accuracy_gate_claim_unbound(tmp_path)[0]
    assert text.startswith("210002:") and "G2_accuracy" in text


def test_a_tick_with_no_block_is_red(tmp_path):
    _row(tmp_path, "210003", {"gates": {"G2_accuracy": True}})
    bad = crs._accuracy_gate_claim_unbound(tmp_path)
    assert len(bad) == 1 and "no accuracy block" in bad[0]


def test_a_block_that_is_not_a_mapping_is_red(tmp_path):
    """A list is not a block, so it evidences the tick no more than an absent one."""
    _row(tmp_path, "210004", {"gates": {"G2_accuracy": True}, "accuracy": [12]})
    bad = crs._accuracy_gate_claim_unbound(tmp_path)
    assert len(bad) == 1 and "no accuracy block" in bad[0]


def test_a_block_of_zero_cases_is_red(tmp_path):
    """0/0 is not a full run of anything."""
    _row(tmp_path, "210005", {"gates": {"G2_accuracy": True}, "accuracy": {"exact": 0, "total": 0}})
    assert len(crs._accuracy_gate_claim_unbound(tmp_path)) == 1


def test_a_missing_count_is_red(tmp_path):
    _row(tmp_path, "210006", {"gates": {"G2_accuracy": True}, "accuracy": {"exact": 12}})
    bad = crs._accuracy_gate_claim_unbound(tmp_path)
    assert len(bad) == 1 and "not two counts" in bad[0]


def test_a_spelled_count_is_not_a_count(tmp_path):
    _row(tmp_path, "210007", {"gates": {"G2_accuracy": True}, "accuracy": {"exact": "12", "total": "12"}})
    assert len(crs._accuracy_gate_claim_unbound(tmp_path)) == 1


def test_a_boolean_count_is_not_a_count(tmp_path):
    _row(tmp_path, "210008", {"gates": {"G2_accuracy": True}, "accuracy": {"exact": True, "total": 1}})
    assert len(crs._accuracy_gate_claim_unbound(tmp_path)) == 1


def test_a_row_that_does_not_tick_the_gate_is_not_judged(tmp_path):
    _row(tmp_path, "210009", {"gates": {"G2_accuracy": False}, "accuracy": {"exact": 3, "total": 12}})
    assert crs._accuracy_gate_claim_unbound(tmp_path) == []


def test_a_none_tick_is_not_judged(tmp_path):
    """None says the gate was not cleared, not that it was."""
    _row(tmp_path, "210010", {"gates": {"G2_accuracy": None}})
    assert crs._accuracy_gate_claim_unbound(tmp_path) == []


def test_a_row_without_gates_is_not_judged(tmp_path):
    _row(tmp_path, "210011", {"accuracy": {"exact": 1, "total": 12}})
    assert crs._accuracy_gate_claim_unbound(tmp_path) == []


def test_gates_that_are_not_a_mapping_are_not_judged(tmp_path):
    _row(tmp_path, "210012", {"gates": ["G2_accuracy"], "accuracy": {"exact": 1, "total": 12}})
    assert crs._accuracy_gate_claim_unbound(tmp_path) == []


def test_a_row_that_is_not_a_mapping_is_not_judged(tmp_path):
    _row(tmp_path, "210013", [1])
    assert crs._accuracy_gate_claim_unbound(tmp_path) == []


def test_an_empty_ledger_is_green(tmp_path):
    assert crs._accuracy_gate_claim_unbound(tmp_path) == []

"""A failed accuracy verdict may not report a full sweep.

``_artifact_pass_accuracy_unbound`` reads one direction: a declared pass must have
``exact == total``.  The other direction -- a failure beside a full sweep -- was
never read, and both numbers are in the block, so the contradiction is arithmetic.

Measured: 56 artifacts and 130 ledger rows state a boolean verdict beside both
counts, and every one of them agrees.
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


def test_a_pass_beside_a_sweep_is_green(tmp_path):
    _artifact(tmp_path, "150000", {"passed": True, "exact": 12, "total": 12})
    assert crs._accuracy_verdict_arithmetic_unbound(tmp_path) == []


def test_a_failure_beside_a_partial_sweep_is_green(tmp_path):
    _artifact(tmp_path, "150001", {"passed": False, "exact": 11, "total": 12})
    assert crs._accuracy_verdict_arithmetic_unbound(tmp_path) == []


def test_a_failure_beside_a_full_sweep_is_red(tmp_path):
    _artifact(tmp_path, "150002", {"passed": False, "exact": 12, "total": 12})
    bad = crs._accuracy_verdict_arithmetic_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("150002/no_gate.json:")


def test_a_row_failing_beside_a_full_sweep_is_red(tmp_path):
    _row(tmp_path, "150003", {"passed": False, "exact": 12, "total": 12})
    bad = crs._accuracy_verdict_arithmetic_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("150003 ledger row:")


def test_the_text_names_both_counts(tmp_path):
    _artifact(tmp_path, "150004", {"passed": False, "exact": 12, "total": 12})
    text = crs._accuracy_verdict_arithmetic_unbound(tmp_path)[0]
    assert "exact=12" in text and "total=12" in text and "full sweep" in text


def test_a_gate_verdict_is_judged_too(tmp_path):
    _artifact(tmp_path, "150005", {"passed": False, "exact": 3, "total": 3}, name="gate.json")
    bad = crs._accuracy_verdict_arithmetic_unbound(tmp_path)
    assert len(bad) == 1 and "gate.json" in bad[0]


def test_the_older_arm_reads_the_other_direction_only(tmp_path):
    """The gap this arm closes: the pass-side arm is silent here."""
    _artifact(tmp_path, "150006", {"passed": False, "exact": 12, "total": 12})
    assert crs._artifact_pass_accuracy_unbound(tmp_path) == []
    assert len(crs._accuracy_verdict_arithmetic_unbound(tmp_path)) == 1


def test_a_block_without_a_verdict_is_not_judged(tmp_path):
    _artifact(tmp_path, "150007", {"exact": 12, "total": 12})
    assert crs._accuracy_verdict_arithmetic_unbound(tmp_path) == []


def test_a_block_without_a_total_is_not_judged(tmp_path):
    _artifact(tmp_path, "150008", {"passed": False, "exact": 12})
    assert crs._accuracy_verdict_arithmetic_unbound(tmp_path) == []


def test_a_block_without_an_exact_count_is_not_judged(tmp_path):
    _artifact(tmp_path, "150009", {"passed": False, "total": 12})
    assert crs._accuracy_verdict_arithmetic_unbound(tmp_path) == []


def test_a_non_boolean_verdict_is_not_judged(tmp_path):
    _artifact(tmp_path, "150010", {"passed": "no", "exact": 12, "total": 12})
    assert crs._accuracy_verdict_arithmetic_unbound(tmp_path) == []


def test_a_boolean_count_is_not_a_number(tmp_path):
    _artifact(tmp_path, "150011", {"passed": False, "exact": True, "total": True})
    assert crs._accuracy_verdict_arithmetic_unbound(tmp_path) == []


def test_a_block_that_is_not_a_mapping_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "150012"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text(json.dumps({"accuracy": [False, 12, 12]}))
    assert crs._accuracy_verdict_arithmetic_unbound(tmp_path) == []


def test_a_float_sweep_is_still_a_sweep(tmp_path):
    _artifact(tmp_path, "150013", {"passed": False, "exact": 12.0, "total": 12})
    assert len(crs._accuracy_verdict_arithmetic_unbound(tmp_path)) == 1


def test_an_empty_tree_is_green(tmp_path):
    assert crs._accuracy_verdict_arithmetic_unbound(tmp_path) == []

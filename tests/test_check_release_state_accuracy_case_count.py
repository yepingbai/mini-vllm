"""An accuracy block must measure the twelve cases the gate fixes.

``_artifact_pass_accuracy_unbound`` holds a declared pass to ``exact == total``,
which a round that measured three cases and got all three satisfies.  The count
itself is checkable and was not checked: 71 artifacts and 129 ledger rows state a
``total``, and every one of them says 12.

The pins hold twelve green, any other count red, and leave the block absent, not a
mapping, or carrying no number unjudged -- an unstated count is a block that did
not say, not a smaller sweep.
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
    return folder / name


def _row(root, run, block):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps({"accuracy": block}))


def test_an_artifact_measuring_twelve_is_green(tmp_path):
    _artifact(tmp_path, "120000", {"exact": 12, "total": 12})
    assert crs._accuracy_case_count_unbound(tmp_path) == []


def test_a_row_measuring_twelve_is_green(tmp_path):
    _row(tmp_path, "120001", {"exact": 12, "total": 12})
    assert crs._accuracy_case_count_unbound(tmp_path) == []


def test_a_float_twelve_is_green(tmp_path):
    _artifact(tmp_path, "120002", {"exact": 12, "total": 12.0})
    assert crs._accuracy_case_count_unbound(tmp_path) == []


def test_an_artifact_measuring_three_is_red(tmp_path):
    _artifact(tmp_path, "120003", {"exact": 3, "total": 3})
    bad = crs._accuracy_case_count_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("120003:")


def test_a_perfect_smaller_sweep_is_still_red(tmp_path):
    """The three-of-three pass the older exact-equals-total arm lets through."""
    _artifact(tmp_path, "120004", {"exact": 3, "total": 3})
    assert crs._artifact_pass_accuracy_unbound(tmp_path) == []
    assert len(crs._accuracy_case_count_unbound(tmp_path)) == 1


def test_a_row_measuring_eight_is_red(tmp_path):
    _row(tmp_path, "120005", {"exact": 8, "total": 8})
    bad = crs._accuracy_case_count_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("120005:")


def test_eleven_of_twelve_is_red(tmp_path):
    _artifact(tmp_path, "120006", {"exact": 11, "total": 11})
    assert len(crs._accuracy_case_count_unbound(tmp_path)) == 1


def test_the_text_names_the_artifact_and_both_counts(tmp_path):
    _artifact(tmp_path, "120007", {"total": 8})
    text = crs._accuracy_case_count_unbound(tmp_path)[0]
    assert "120007" in text and "8 cases" in text and "12" in text


def test_the_row_text_says_it_is_the_row(tmp_path):
    _row(tmp_path, "120008", {"total": 10})
    text = crs._accuracy_case_count_unbound(tmp_path)[0]
    assert text.startswith("120008:") and "ledger row" in text


def test_a_block_that_is_not_a_mapping_is_not_judged(tmp_path):
    _artifact(tmp_path, "120009", [12, 12])
    assert crs._accuracy_case_count_unbound(tmp_path) == []


def test_a_block_without_a_total_is_not_judged(tmp_path):
    _artifact(tmp_path, "120010", {"exact": 12, "passed": True})
    assert crs._accuracy_case_count_unbound(tmp_path) == []


def test_a_row_without_the_block_is_not_judged(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "120011.json").write_text(json.dumps({"decision": "rejected"}))
    assert crs._accuracy_case_count_unbound(tmp_path) == []


def test_a_total_that_is_not_a_number_is_not_judged(tmp_path):
    _artifact(tmp_path, "120012", {"total": "12"})
    assert crs._accuracy_case_count_unbound(tmp_path) == []


def test_a_boolean_total_is_not_judged(tmp_path):
    _artifact(tmp_path, "120013", {"total": True})
    assert crs._accuracy_case_count_unbound(tmp_path) == []


def test_gate_and_no_gate_are_both_judged(tmp_path):
    _artifact(tmp_path, "120014", {"total": 5}, name="gate.json")
    bad = crs._accuracy_case_count_unbound(tmp_path)
    assert len(bad) == 1 and "gate.json" in bad[0]


def test_an_empty_tree_is_green(tmp_path):
    assert crs._accuracy_case_count_unbound(tmp_path) == []

"""The gate registry must list the ledger's rows and count its own entries.

Measured: 1447 entries against 1447 ledger rows, 0 decision mismatches, 0
``created_at`` mismatches, every ``by_status``/``by_decision`` cross and every
``summary`` count equal to the entries that carry it, and the exempt set equal
to the 23 entries flagged ``exempt``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

ROWS = (
    {"run_id": "010008", "created_at": "2026-11-30T01:17:36+0800",
     "decision": "accepted", "status": "measured_clean", "exempt": False},
    {"run_id": "011820", "created_at": "2026-11-30T01:41:24+0800",
     "decision": "rejected", "status": "measured_unstable", "exempt": False},
    {"run_id": "015004", "created_at": "2026-11-30T02:09:02+0800",
     "decision": "rejected", "status": "not_assessed", "exempt": True},
    {"run_id": "021011", "created_at": "2026-11-30T02:23:30+0800",
     "decision": "timeout", "status": "not_assessed", "exempt": False},
)


def _registry(entries=None, by_status=None, by_decision=None, exempt=None,
              summary=None, **overrides):
    entries = entries if entries is not None else [dict(row) for row in ROWS]
    body = {
        "schema_version": 1,
        "rule": "scripts.record_ledger.reproducibility",
        "source": "benchmarks/ledger/*.json",
        "entries": entries,
        "by_status": by_status if by_status is not None else {
            "contradiction": 0, "measured_clean": 1, "measured_unstable": 1,
            "not_assessed": 2, "recorded_false_unmeasured": 0,
            "recorded_true_unmeasured": 0},
        "by_decision": by_decision if by_decision is not None else {
            "accepted": {"contradiction": 0, "measured_clean": 1,
                         "measured_unstable": 0, "not_assessed": 0,
                         "recorded_false_unmeasured": 0,
                         "recorded_true_unmeasured": 0},
            "rejected": {"contradiction": 0, "measured_clean": 0,
                         "measured_unstable": 1, "not_assessed": 1,
                         "recorded_false_unmeasured": 0,
                         "recorded_true_unmeasured": 0},
            "timeout": {"contradiction": 0, "measured_clean": 0,
                        "measured_unstable": 0, "not_assessed": 1,
                        "recorded_false_unmeasured": 0,
                        "recorded_true_unmeasured": 0}},
        "invariant": {"rule": "no recorded G4 without metrics",
                      "exempt_run_ids": exempt if exempt is not None else ["015004"],
                      "violations": []},
        "summary": summary if summary is not None else {
            "entries": 4, "gates_assessed_clean": 1, "measured_entries": 2,
            "measured_entries_that_move": 0, "measured_unstable": 1, "moves": 0,
            "not_assessed": 2, "recorded_true_unmeasured": 0, "true_to_false": 0},
    }
    body.update(overrides)
    return body


def _tree(root, registry=None, rows=ROWS, drop_registry=False, text=None):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row))
    if drop_registry:
        return
    target = Path(root) / "benchmarks" / "results" / "gate_registry.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text if text is not None else
                      json.dumps(registry if registry is not None else _registry()))


def test_the_intact_tree_carries_no_contradiction(tmp_path):
    _tree(tmp_path)
    assert crs._gate_registry_tally_unbound(tmp_path) == []


def test_a_tree_without_a_registry_is_not_judged(tmp_path):
    _tree(tmp_path, drop_registry=True)
    assert crs._gate_registry_tally_unbound(tmp_path) == []


def test_an_unreadable_registry_is_red(tmp_path):
    _tree(tmp_path, text="{not json")
    assert any("unreadable" in one for one in crs._gate_registry_tally_unbound(tmp_path))


def test_a_registry_without_entries_is_red(tmp_path):
    _tree(tmp_path, registry={"schema_version": 1})
    assert any("no entries" in one for one in crs._gate_registry_tally_unbound(tmp_path))


def test_a_run_listed_twice_is_red(tmp_path):
    _tree(tmp_path, registry=_registry(entries=[dict(ROWS[0]), dict(ROWS[0]),
                                                dict(ROWS[1]), dict(ROWS[2]),
                                                dict(ROWS[3])]))
    assert any("lists the round twice" in one
               for one in crs._gate_registry_tally_unbound(tmp_path))


def test_a_ledger_row_the_registry_omits_is_red(tmp_path):
    _tree(tmp_path, registry=_registry(entries=[dict(row) for row in ROWS[:3]]))
    assert any("010008" not in one and "021011: a ledger row the registry does not "
               "list" in one for one in crs._gate_registry_tally_unbound(tmp_path))


def test_a_run_the_ledger_does_not_hold_is_red(tmp_path):
    extra = dict(ROWS[0], run_id="030001")
    _tree(tmp_path, registry=_registry(entries=[dict(row) for row in ROWS] + [extra]))
    assert any("030001: the registry lists a run the ledger does not hold" in one
               for one in crs._gate_registry_tally_unbound(tmp_path))


def test_a_decision_that_differs_is_red(tmp_path):
    flipped = [dict(row) for row in ROWS]
    flipped[1]["decision"] = "accepted"
    _tree(tmp_path, registry=_registry(entries=flipped))
    assert any("011820" in one and "accepted" in one
               for one in crs._gate_registry_tally_unbound(tmp_path))


def test_a_created_at_that_differs_is_red(tmp_path):
    retimed = [dict(row) for row in ROWS]
    retimed[2]["created_at"] = "2026-11-30T02:11:02+0800"
    _tree(tmp_path, registry=_registry(entries=retimed))
    assert any("015004" in one and "registry dates" in one
               for one in crs._gate_registry_tally_unbound(tmp_path))


def test_a_by_status_count_that_does_not_count_is_red(tmp_path):
    _tree(tmp_path, registry=_registry(by_status={
        "contradiction": 0, "measured_clean": 2, "measured_unstable": 1,
        "not_assessed": 2, "recorded_false_unmeasured": 0,
        "recorded_true_unmeasured": 0}))
    assert any("by_status['measured_clean'] is 2 over the 1 entries" in one
               for one in crs._gate_registry_tally_unbound(tmp_path))


def test_a_status_the_tally_drops_is_red(tmp_path):
    _tree(tmp_path, registry=_registry(by_status={
        "contradiction": 0, "measured_clean": 1, "measured_unstable": 1,
        "recorded_false_unmeasured": 0, "recorded_true_unmeasured": 0}))
    assert any("by_status does not count the 2 entries with status 'not_assessed'" in one
               for one in crs._gate_registry_tally_unbound(tmp_path))


def test_a_decision_whose_block_does_not_sum_is_red(tmp_path):
    broken = {name: dict(block) for name, block in
              _registry()["by_decision"].items()}
    broken["rejected"]["not_assessed"] = 0
    _tree(tmp_path, registry=_registry(by_decision=broken))
    assert any("by_decision['rejected'] sums to 1 over the 2 entries" in one
               for one in crs._gate_registry_tally_unbound(tmp_path))


def test_a_decision_cross_cell_that_wrong_is_red(tmp_path):
    broken = {name: dict(block) for name, block in
              _registry()["by_decision"].items()}
    broken["rejected"]["measured_unstable"] = 0
    broken["rejected"]["measured_clean"] = 1
    _tree(tmp_path, registry=_registry(by_decision=broken))
    assert any("by_decision['rejected']['measured_unstable'] is 0 over the 1 entries"
               in one for one in crs._gate_registry_tally_unbound(tmp_path))


def test_an_exempt_set_that_differs_is_red(tmp_path):
    _tree(tmp_path, registry=_registry(exempt=["015004", "021011"]))
    assert any("the invariant exempts 2 runs over the 1 entries" in one
               for one in crs._gate_registry_tally_unbound(tmp_path))


def test_a_summary_count_that_differs_is_red(tmp_path):
    broken = dict(_registry()["summary"], measured_entries=3)
    _tree(tmp_path, registry=_registry(summary=broken))
    assert any("summary measured_entries is 3 over the 2 entries" in one
               for one in crs._gate_registry_tally_unbound(tmp_path))

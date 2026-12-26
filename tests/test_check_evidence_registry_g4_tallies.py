"""A47: the registry's G4 headlines and violation list must count its own rows."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402

ENTRIES = [
    {"run_id": "100001", "metrics": "measured", "recorded_g4": True, "structural_g4": True},
    {"run_id": "100002", "metrics": "measured", "recorded_g4": True, "structural_g4": False},
    {"run_id": "100003", "metrics": "", "recorded_g4": True, "structural_g4": True},
]
EXEMPT = ["100003"]


def _payload(entries=None, exempt=None, violations=None):
    entries = ENTRIES if entries is None else entries
    exempt = EXEMPT if exempt is None else exempt
    measured = [e for e in entries if e["metrics"] == "measured"]
    moves = [e for e in entries if e["recorded_g4"] != e["structural_g4"]]
    if violations is None:
        violations = [e["run_id"] for e in entries
                      if e["run_id"] not in exempt and e["recorded_g4"] is True
                      and e["metrics"] != "measured"]
    return {
        "entries": entries,
        "summary": {
            "measured_entries": len(measured),
            "measured_entries_that_move": sum(
                1 for e in measured if e["recorded_g4"] != e["structural_g4"]),
            "moves": len(moves),
            "true_to_false": sum(1 for e in moves if e["recorded_g4"] is True
                                 and e["structural_g4"] is False),
        },
        "invariant": {"exempt_run_ids": exempt, "violations": violations},
    }


def _repo(tmp_path, payload=None):
    base = tmp_path / "repo" / "benchmarks"
    (base / "ledger").mkdir(parents=True)
    (base / "ledger" / "100001.json").write_text("{}")
    (base / "results" / "gates" / "x").mkdir(parents=True)
    if payload is None:
        payload = _payload()
    (base / "results" / "gate_registry.json").write_text(json.dumps(payload))
    return base


def _scan(base):
    rep, counts = [], []
    ce.check_registry_g4_tallies(rep, [str(base / "results" / "gates" / "x")], counts)
    return rep, counts


def test_a_registry_that_counts_its_own_g4_rows_passes(tmp_path):
    rep, counts = _scan(_repo(tmp_path))
    assert rep == []
    assert counts == [1, 8, 8, 0]


def test_a_headline_that_moved_is_caught(tmp_path):
    payload = _payload()
    payload["summary"]["moves"] = 0
    rep, counts = _scan(_repo(tmp_path, payload))
    assert [r["check"] for r in rep] == ["A47-registry-g4-tally-drift"]
    assert "moves" in rep[0]["msg"]
    assert counts == [1, 8, 7, 0]


def test_a_violation_the_list_omits_is_caught(tmp_path):
    rep, counts = _scan(_repo(tmp_path, _payload(exempt=[], violations=[])))
    assert [r["check"] for r in rep] == ["A47-registry-g4-tally-drift"]
    assert "missing from the list" in rep[0]["msg"]
    assert counts == [1, 7, 6, 0]


def test_a_listed_row_that_does_not_break_the_rule_is_caught(tmp_path):
    payload = _payload(exempt=[], violations=["100001"])
    rep, counts = _scan(_repo(tmp_path, payload))
    assert [r["check"] for r in rep] == ["A47-registry-g4-tally-drift"]
    assert "do not mark as a violation" in rep[0]["msg"]
    assert counts == [1, 10, 7, 0]


def test_an_exemption_for_a_row_that_does_not_exist_is_caught(tmp_path):
    payload = _payload(exempt=EXEMPT + ["100009"])
    rep, counts = _scan(_repo(tmp_path, payload))
    assert [r["check"] for r in rep] == ["A47-registry-g4-tally-drift"]
    assert "100009" in rep[0]["msg"]
    assert counts == [1, 9, 8, 0]


def test_a_missing_registry_is_unreadable_not_matched(tmp_path):
    base = _repo(tmp_path)
    base.joinpath("results", "gate_registry.json").unlink()
    rep, counts = _scan(base)
    assert rep == []
    assert counts == [0, 0, 0, 1]

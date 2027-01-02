"""The approval a gate records may be the string key, not only ``approved.id``.

``proposals_decision.json`` records the TL's approval in two shapes: the object
key ``approved.id`` (what ``record_ledger`` writes) and the string key
``approved_proposal`` (what the earlier era wrote, and what A220 already reads
at ``check_evidence.py:27152``).  Three readers bind a ledger row to that
approval -- A17 (``check_evidence.check_ledger_approval``), the writer
(``record_ledger.proposal_approval_mismatch``) and the publisher
(``prelease_publish.proposal_approval_mismatch``) -- and every one of them read
only ``approved.id``.  A row whose gate recorded the string key was therefore
dropped *before* the comparison: the citation was never checked, and the
checker, the writer and the publisher all exited 0.

The real witness is ``benchmarks/ledger/214357.json``
(``proposal_id 214357-mem-mirror-budget-charge``) against
``benchmarks/results/gates/214357/proposals_decision.json``
(``"approved": null, "approved_proposal": "214357-mem-mirror-budget-charge"``).

Two properties are pinned here besides the fallback itself: the object key wins
when it names an id (no row that binds today may change *which* approval it is
bound to), and the fallback is id-shaped only -- the archive's 66 prose-era
sentences and 3 other-cycle ids must stay unbound.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402
from scripts import prelease_publish as pp  # noqa: E402
from scripts import record_ledger as rl  # noqa: E402

CYCLE = "900010"
ID = "900010-mem-mirror-budget-charge"
OTHER = "900010-someone-elses"
PROSE = "the scalar the gate compares must be the median of the sample stored beside it"


def _archive(tmp_path: Path, decision: dict, cited: str = ID, cycle: str = CYCLE):
    """A one-row archive: benchmarks/ledger/<cycle>.json + its decision file."""
    ledger = tmp_path / "benchmarks" / "ledger"
    gates = tmp_path / "benchmarks" / "results" / "gates"
    gate = gates / cycle
    ledger.mkdir(parents=True, exist_ok=True)
    gate.mkdir(parents=True, exist_ok=True)
    (ledger / f"{cycle}.json").write_text(
        json.dumps({"run_id": cycle, "decision": "rejected", "proposal_id": cited}, indent=1)
    )
    (gate / "proposals_decision.json").write_text(json.dumps(decision, indent=1))
    return tmp_path / "benchmarks", gates, ledger, gate


def _a17(tree: Path):
    rep, counts = [], []
    ce.check_ledger_approval(rep, [str(tree)], counts)
    return rep, counts


def test_a17_binds_a_row_to_the_string_key(tmp_path):
    """Today: the row is dropped before the comparison, so nothing is bound."""
    tree, _, _, _ = _archive(
        tmp_path, {"approved": None, "approved_proposal": ID})

    rep, counts = _a17(tree)

    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a17_reports_a_citation_the_string_key_never_approved(tmp_path):
    """The defect: a citation nobody approved passes A17 with zero findings."""
    tree, _, _, _ = _archive(
        tmp_path, {"approved": None, "approved_proposal": ID}, cited=OTHER)

    rep, counts = _a17(tree)

    assert [f["check"] for f in rep] == ["A17-approval-unbound"]
    assert rep[0]["level"] == "ERROR"
    assert OTHER in rep[0]["msg"] and ID in rep[0]["msg"]
    assert counts == [1, 1, 0, 1]


def test_the_writer_refuses_the_citation_the_string_key_never_approved(tmp_path, monkeypatch):
    _, gates, _, _ = _archive(
        tmp_path, {"approved": None, "approved_proposal": ID}, cited=OTHER)
    monkeypatch.setattr(rl, "GATE_EVIDENCE_ROOT", gates)

    refused = rl.proposal_approval_mismatch(CYCLE, OTHER)

    assert refused is not None and ID in refused and OTHER in refused
    # the approval the string key does name is accepted, so the fallback does
    # not become a blanket refusal
    assert rl.proposal_approval_mismatch(CYCLE, ID) is None


def test_the_writer_exits_nonzero_instead_of_recording_it(tmp_path, monkeypatch):
    """Exit code 0 today, 1 after: the row is immutable once written."""
    _, gates, _, gate = _archive(
        tmp_path, {"approved": None, "approved_proposal": ID}, cited=OTHER)
    (gate / "comparison.json").write_text(json.dumps(
        {"kind": "gate_comparison", "cycle": CYCLE, "decision": "rejected", "passed": False}))
    out = tmp_path / "out"  # not the archive's own ledger dir: the row must not pre-exist
    monkeypatch.setattr(rl, "GATE_EVIDENCE_ROOT", gates)
    monkeypatch.setattr(sys, "argv", [
        "record_ledger.py", "--comparison", str(gate / "comparison.json"),
        "--out-dir", str(out), "--run-id", CYCLE,
        "--branch", "bench-dev-improved-x", "--proposal-id", OTHER,
        "--decision", "rejected", "--reason", "test",
    ])

    with pytest.raises(SystemExit) as excinfo:
        rl.main()

    assert ID in str(excinfo.value) and OTHER in str(excinfo.value)
    assert not (out / f"{CYCLE}.json").exists()


def test_the_publisher_refuses_the_row_the_string_key_never_approved(tmp_path, monkeypatch):
    _, gates, ledger, _ = _archive(
        tmp_path, {"approved": None, "approved_proposal": ID}, cited=OTHER)
    monkeypatch.setattr(pp, "GATES", gates)
    monkeypatch.setattr(pp, "LEDGER", ledger)

    refused = pp.proposal_approval_mismatch(CYCLE)

    assert refused is not None and ID in refused and OTHER in refused


def test_the_publisher_accepts_the_row_the_string_key_names(tmp_path, monkeypatch):
    _, gates, ledger, _ = _archive(
        tmp_path, {"approved": None, "approved_proposal": ID}, cited=ID)
    monkeypatch.setattr(pp, "GATES", gates)
    monkeypatch.setattr(pp, "LEDGER", ledger)

    assert pp.proposal_approval_mismatch(CYCLE) is None


def test_the_object_key_still_decides_when_it_names_an_id(tmp_path, monkeypatch):
    """Precedence: 586 rows bind through the object key today and must not move."""
    decision = {"approved": {"id": ID}, "approved_proposal": "999999-another-cycle"}
    tree, gates, ledger, _ = _archive(tmp_path, decision)
    monkeypatch.setattr(rl, "GATE_EVIDENCE_ROOT", gates)
    monkeypatch.setattr(pp, "GATES", gates)
    monkeypatch.setattr(pp, "LEDGER", ledger)

    rep, counts = _a17(tree)

    assert rep == [] and counts == [1, 1, 1, 0]
    assert rl.proposal_approval_mismatch(CYCLE, ID) is None
    assert pp.proposal_approval_mismatch(CYCLE) is None


@pytest.mark.parametrize("value", [PROSE, "999999-another-cycle", ""])
def test_a_string_key_that_does_not_name_this_cycle_stays_unbound(tmp_path, value):
    """66 prose sentences + 3 other-cycle ids in the archive: no binding, no finding."""
    tree, _, _, _ = _archive(tmp_path, {"approved": None, "approved_proposal": value})

    rep, counts = _a17(tree)

    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_the_three_readers_share_one_resolver():
    """Two copies of the rule are how the three readers drifted apart."""
    assert ce.approved_id is rl.approved_id is pp.approved_id

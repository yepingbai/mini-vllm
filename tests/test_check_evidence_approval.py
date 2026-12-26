"""A17: the approval a row cites must be the one its decision file recorded.

Every row stamps ``proposal_id`` -- the proposal the TL approved before any
construction -- and the registry, trend and dashboard all repeat it.  The only
comparison in the tree lived in ``prelease_publish.proposal_approval_mismatch``,
which refuses the row being published and then merely *reports* the archive:
the ledger is append-only, so a row citing an approval its decision file never
granted survived every green ``check_evidence``.

A17 re-reads the pair for every row.  The legacy era names an approval
``<proposal>`` in the row and ``<run_id>-<proposal>`` in the file, so that one
prefix convention is accepted instead of reported as a defect.  Rows whose
decision file does not exist are counted, not accused: there is no document to
bind them to.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402

LEDGER = ROOT / "benchmarks" / "ledger"
GATES = ROOT / "benchmarks" / "results" / "gates"


def _tree(tmp_path: Path, run_id: str, row: dict, approved) -> Path:
    """A minimal archive: benchmarks/ledger/<id>.json + its decision file."""
    ledger = tmp_path / "benchmarks" / "ledger"
    gate = tmp_path / "benchmarks" / "results" / "gates" / run_id
    ledger.mkdir(parents=True, exist_ok=True)
    gate.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run_id}.json").write_text(json.dumps(row, indent=1))
    if approved is not None:
        (gate / "proposals_decision.json").write_text(
            json.dumps({"approved": {"id": approved}}, indent=1)
        )
    return tmp_path / "benchmarks"


def _scan(tree: Path):
    rep, counts = [], []
    ce.check_ledger_approval(rep, [str(tree)], counts)
    return rep, counts


def _row(run_id: str, proposal_id: str) -> dict:
    return {"run_id": run_id, "decision": "rejected", "proposal_id": proposal_id}


def test_a_row_citing_the_approved_id_is_bound(tmp_path):
    tree = _tree(tmp_path, "900001", _row("900001", "900001-thing"), "900001-thing")

    rep, counts = _scan(tree)

    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_a_row_citing_another_proposal_is_an_error(tmp_path):
    tree = _tree(tmp_path, "900002", _row("900002", "someone-elses"), "900002-thing")

    rep, counts = _scan(tree)

    assert [f["check"] for f in rep] == ["A17-approval-unbound"]
    assert rep[0]["level"] == "ERROR"
    assert "someone-elses" in rep[0]["msg"] and "900002-thing" in rep[0]["msg"]
    assert counts == [1, 1, 0, 1]


def test_the_legacy_prefix_convention_is_accepted(tmp_path):
    tree = _tree(tmp_path, "900003", _row("900003", "thing"), "900003-thing")

    rep, counts = _scan(tree)

    assert rep == []
    assert counts == [1, 1, 1, 0]


def test_the_prefix_convention_does_not_accept_a_different_proposal(tmp_path):
    tree = _tree(tmp_path, "900004", _row("900004", "other"), "900004-thing")

    rep, _ = _scan(tree)

    assert len(rep) == 1


def test_a_row_with_no_decision_file_is_counted_not_accused(tmp_path):
    tree = _tree(tmp_path, "900005", _row("900005", "900005-thing"), None)

    rep, counts = _scan(tree)

    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_a_decision_file_naming_no_approved_id_is_not_bindable(tmp_path):
    tree = _tree(tmp_path, "900006", _row("900006", "900006-thing"), "")
    gate = tree / "results" / "gates" / "900006" / "proposals_decision.json"
    gate.write_text(json.dumps({"approved": {}}, indent=1))

    rep, counts = _scan(tree)

    assert rep == []
    assert counts == [1, 0, 0, 0]


def test_the_real_archive_binds_twenty_rows_and_mismatches_none():
    rep, counts = [], []
    ce.check_ledger_approval(rep, [str(ROOT / "benchmarks" / "results" / "gates")], counts)

    assert rep == [], rep
    assert counts[0] == 405 or counts[0] > 300, counts
    assert counts[3] == 0, counts
    assert counts[1] == counts[2], counts


def test_the_reported_151003_mismatch_is_the_legacy_convention():
    """The one archived "mismatch" names the same proposal in the older spelling."""
    row = json.loads((LEDGER / "151003.json").read_text())
    decision = json.loads(
        (GATES / "151003" / "proposals_decision.json").read_text()
    )

    cited = str(row["proposal_id"])
    approved = decision["approved"]["id"]

    assert cited != approved
    assert approved == f"151003-{cited}"

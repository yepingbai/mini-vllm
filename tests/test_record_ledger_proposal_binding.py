"""The approval a row cites must be the one its gate directory records.

``record_ledger.py`` copied ``--proposal-id`` verbatim, so a row could cite a
proposal nobody approved and still exit 0 -- and the ledger is append-only, so
the archive keeps it.  Both later readers already refuse that row:
``check_evidence`` raises ``A17-approval-unbound`` as a hard ERROR and
``prelease_publish`` refuses to publish it.  The writer was the missing place.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import record_ledger as rl  # noqa: E402


def _tree(tmp_path, cited, approved="lane-a", run_id="164007-r2"):
    gates = tmp_path / "gates"
    gate = gates / run_id
    gate.mkdir(parents=True)
    (gate / "comparison.json").write_text(
        json.dumps({"kind": "gate_comparison", "cycle": run_id,
                    "decision": "rejected", "passed": False})
    )
    (gate / "proposals_decision.json").write_text(
        json.dumps({"run_id": run_id, "approved": {"id": approved}, "filed": ["lane-a"],
                    "lane_count": 1})
    )
    return gates, gate / "comparison.json", tmp_path / "ledger"


def _record(monkeypatch, gates, comparison, cited, ledger, run_id="164007-r2"):
    monkeypatch.setattr(rl, "GATE_EVIDENCE_ROOT", gates)
    monkeypatch.setattr(sys, "argv", [
        "record_ledger.py", "--comparison", str(comparison),
        "--out-dir", str(ledger), "--run-id", run_id,
        "--branch", "bench-dev-improved-x", "--proposal-id", cited,
        "--decision", "rejected", "--reason", "test",
    ])
    rl.main()
    return ledger / f"{run_id}.json"


def test_a_row_citing_an_unapproved_proposal_is_refused_before_any_write(tmp_path, monkeypatch):
    gates, comparison, ledger = _tree(tmp_path, cited="totally-invented")
    with pytest.raises(SystemExit) as excinfo:
        _record(monkeypatch, gates, comparison, "totally-invented", ledger)
    assert "lane-a" in str(excinfo.value) and "totally-invented" in str(excinfo.value)
    assert not (ledger / "164007-r2.json").exists()


def test_the_approved_proposal_is_recorded(tmp_path, monkeypatch):
    gates, comparison, ledger = _tree(tmp_path, cited="lane-a")
    assert _record(monkeypatch, gates, comparison, "lane-a", ledger).exists()


def test_the_legacy_run_id_prefixed_approval_is_accepted(tmp_path, monkeypatch):
    gates, comparison, ledger = _tree(
        tmp_path, cited="profile-attribution", approved="164007-r2-profile-attribution")
    assert _record(monkeypatch, gates, comparison, "profile-attribution", ledger).exists()


def test_a_cycle_without_a_decision_file_has_nothing_to_bind(tmp_path, monkeypatch):
    gates, comparison, ledger = _tree(tmp_path, cited="lane-a")
    (gates / "164007-r2" / "proposals_decision.json").unlink()
    assert _record(monkeypatch, gates, comparison, "anything", ledger).exists()


@pytest.mark.parametrize("approved_raw", ["lane-a", ["lane-a"], 7])
def test_a_non_dict_approved_makes_no_claim_instead_of_crashing(
        tmp_path, monkeypatch, approved_raw):
    """``approved`` is not always an object; a scalar is "no claim", not a crash.

    ``record_ledger`` read ``(decision.get("approved") or {}).get("id")``
    unguarded, so a decision file whose ``approved`` is a plain string (or a
    list, or a number) killed the recorder with
    ``AttributeError: 'str' object has no attribute 'get'`` *before* any row was
    written -- an exit traceback, not the controlled ``SystemExit`` refusal the
    rest of the tooling raises.  A17 (``check_evidence.check_ledger_approval``)
    already guards the same read with ``isinstance(..., dict)`` and silently
    skips such a file, so the writer must agree with the reader it feeds: a
    non-dict ``approved`` names no id, the gate directory makes no claim, and
    the row is written unchanged by the binding rule.
    """
    gates, comparison, ledger = _tree(tmp_path, cited="totally-invented")
    (gates / "164007-r2" / "proposals_decision.json").write_text(
        json.dumps({"run_id": "164007-r2", "approved": approved_raw,
                    "filed": ["lane-a"], "lane_count": 1})
    )
    row = _record(monkeypatch, gates, comparison, "totally-invented", ledger)
    assert row.exists()
    assert json.loads(row.read_text())["proposal_id"] == "totally-invented"


"""The approval a ledger row cites must be the one its decision file records.

``proposal_id`` is copied into the registry, the trend and the dashboard as this
cycle's TL approval, while ``gates/<run_id>/proposals_decision.json`` holds the
record of what was approved.  Nothing compared them, so a row could name a
proposal the file never approved and the publish would certify it anyway.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import prelease_publish as pp  # noqa: E402


def _tree(tmp_path, cited="lane-a", approved="lane-a"):
    gates = tmp_path / "gates"
    ledger = tmp_path / "ledger"
    (gates / "164007-r2").mkdir(parents=True)
    ledger.mkdir()
    (gates / "164007-r2" / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": approved}, "lane_count": 1})
    )
    (ledger / "164007-r2.json").write_text(json.dumps({"run_id": "164007-r2", "proposal_id": cited}))
    return gates, ledger


def test_a_matching_approval_passes_silently(tmp_path, monkeypatch):
    gates, ledger = _tree(tmp_path)
    monkeypatch.setattr(pp, "GATES", gates)
    monkeypatch.setattr(pp, "LEDGER", ledger)
    assert pp.proposal_approval_mismatch("164007-r2") is None


def test_a_row_naming_another_proposal_is_refused_before_any_write(tmp_path, monkeypatch, capsys):
    gates, ledger = _tree(tmp_path, cited="lane-b", approved="lane-a")

    def boom(*_a, **_k):
        raise AssertionError("a refused publish wrote something")

    monkeypatch.setattr(pp, "GATES", gates)
    monkeypatch.setattr(pp, "LEDGER", ledger)
    monkeypatch.setattr(pp, "VERSIONS", tmp_path / "versions")
    monkeypatch.setattr(pp, "git", lambda *a, **k: "prerelease")
    monkeypatch.setattr(pp, "py", boom)
    monkeypatch.setattr(pp, "run", boom)
    monkeypatch.setattr(pp, "unrecorded_gate_dir", lambda: None)
    monkeypatch.setattr(pp, "unrecorded_run", lambda *_a, **_k: None)
    monkeypatch.setattr(pp, "unreadable_release_manifest", lambda *_a, **_k: None)
    monkeypatch.setattr(pp, "violation_before_freeze", lambda *_a, **_k: None)
    monkeypatch.setattr(sys, "argv", ["prelease_publish.py", "--run-id", "164007-r2", "--no-trend", "--no-dashboard"])
    assert pp.main() == 1
    out = capsys.readouterr().out
    assert "lane-b" in out and "lane-a" in out and "refusing to publish" in out


def test_a_cycle_without_a_decision_file_has_nothing_to_bind(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    (ledger / "164007-r2.json").write_text(json.dumps({"proposal_id": "lane-b"}))
    monkeypatch.setattr(pp, "GATES", tmp_path / "gates")
    monkeypatch.setattr(pp, "LEDGER", ledger)
    assert pp.proposal_approval_mismatch("164007-r2") is None


def test_the_archive_reports_the_one_known_disagreement(monkeypatch):
    """The autouse conftest redirects pp.GATES, so point it back at the archive."""
    """Append-only history: 151003 cites a profile its decision file never approved.

    Pinned on purpose -- this is the audit contract, not a convenience. The
    report exists because no publish can repair the row, and a buried defect is
    indistinguishable from no defect.
    """
    root = Path(__file__).resolve().parent.parent
    monkeypatch.setattr(pp, "GATES", root / "benchmarks" / "results" / "gates")
    monkeypatch.setattr(pp, "LEDGER", root / "benchmarks" / "ledger")
    messages = pp.archive_proposal_mismatches()
    assert len(messages) == 1
    assert "151003" in messages[0]
    assert "profile-attribution" in messages[0] and "151003-profile-attribution" in messages[0]


def test_a_bound_archive_reports_nothing(tmp_path, monkeypatch):
    gates, ledger = _tree(tmp_path)
    monkeypatch.setattr(pp, "GATES", gates)
    monkeypatch.setattr(pp, "LEDGER", ledger)
    assert pp.archive_proposal_mismatches() == []


def test_an_unreadable_decision_file_is_not_silence(tmp_path, monkeypatch):
    """A corrupt record used to make the binding check pass by not parsing."""
    gates, ledger = _tree(tmp_path)
    (gates / "164007-r2" / "proposals_decision.json").write_text('{"approved": {"id": "lane-a"')
    monkeypatch.setattr(pp, "GATES", gates)
    monkeypatch.setattr(pp, "LEDGER", ledger)
    message = pp.proposal_approval_mismatch("164007-r2")
    assert message is not None and "cannot be read" in message


def test_a_decision_file_that_is_not_an_object_is_refused(tmp_path, monkeypatch):
    gates, ledger = _tree(tmp_path)
    (gates / "164007-r2" / "proposals_decision.json").write_text("[]")
    monkeypatch.setattr(pp, "GATES", gates)
    monkeypatch.setattr(pp, "LEDGER", ledger)
    message = pp.proposal_approval_mismatch("164007-r2")
    assert message is not None and "not a decision record" in message

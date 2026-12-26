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


def test_a_string_approved_field_is_refused_not_a_crash(tmp_path, monkeypatch):
    """A hand-written ``"approved": "<id>"`` used to raise AttributeError.

    ``(decision.get("approved") or {}).get("id")`` calls ``.get`` on whatever the
    field holds, so a string -- the obvious thing to write by hand -- crashed
    with ``'str' object has no attribute 'get'`` instead of saying which file was
    malformed.  The tool's own verdict is unchanged (refuse, before any write);
    only the sentence is.
    """
    gates, ledger = _tree(tmp_path)
    (gates / "164007-r2" / "proposals_decision.json").write_text(json.dumps({"approved": "lane-a"}))
    monkeypatch.setattr(pp, "GATES", gates)
    monkeypatch.setattr(pp, "LEDGER", ledger)
    message = pp.proposal_approval_mismatch("164007-r2")
    assert message is not None and "not a decision record" in message
    assert "164007-r2" in message


def test_every_truthy_non_object_approval_shape_is_refused_the_same_way(tmp_path, monkeypatch):
    """The refusal set is exactly the set that crashed, so no shape flips quietly."""
    for shape in ("lane-a", ["lane-a"], 7, True):
        gates, ledger = _tree(tmp_path / repr(shape).replace("/", "_"))
        (gates / "164007-r2" / "proposals_decision.json").write_text(json.dumps({"approved": shape}))
        monkeypatch.setattr(pp, "GATES", gates)
        monkeypatch.setattr(pp, "LEDGER", ledger)
        message = pp.proposal_approval_mismatch("164007-r2")
        assert message is not None and "not a decision record" in message, shape


def test_a_missing_or_null_approved_field_keeps_the_binding_quiet(tmp_path, monkeypatch):
    """310 archived files have no ``approved`` key and 3 hold null: none of them
    crashed before, and none of them may start refusing now."""
    for payload in ({}, {"approved": None}, {"approved": []}, {"approved": ""}):
        gates, ledger = _tree(tmp_path / repr(payload).replace("/", "_").replace("{", "").replace("}", ""))
        (gates / "164007-r2" / "proposals_decision.json").write_text(json.dumps(payload))
        monkeypatch.setattr(pp, "GATES", gates)
        monkeypatch.setattr(pp, "LEDGER", ledger)
        assert pp.proposal_approval_mismatch("164007-r2") is None, payload


def test_the_archive_reports_a_malformed_approval_without_dying(tmp_path, monkeypatch):
    """The archive scan is unconditional: one bad file must not take down the tool.

    ``archive_proposal_mismatches`` walks every ledger row on every run, so a
    single malformed decision file used to wedge *all* later publishes -- including
    ``--check`` -- with a traceback naming neither the run nor the file.
    """
    gates, ledger = _tree(tmp_path)
    (gates / "164007-r2" / "proposals_decision.json").write_text(json.dumps({"approved": "lane-a"}))
    monkeypatch.setattr(pp, "GATES", gates)
    monkeypatch.setattr(pp, "LEDGER", ledger)
    messages = pp.archive_proposal_mismatches()
    assert len(messages) == 1 and "not a decision record" in messages[0]

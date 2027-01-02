"""G0 was the last gate bit on the release path that could be true without evidence.

``G0_scope`` is stored as ``bool(tl_approval)``, so any non-empty token satisfies
it, and no reader re-derived the field: ``G1_tests`` reads the row's
``pytest.json``, ``G5_review`` replays the writer's signoff rule and
``timed_path_untouched`` is checked against ``changed_files``, but ``tl_approval``
was only ever *written*.  The writer's rule is ``APPROVED:<this proposal_id>``
(``record_ledger.approval_format_error``); these tests pin the reader that now
replays it, including the three pre-contract rows that archive keeps as-is.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _accepted(run_id="130444", proposal_id="p4risk", approval=None):
    cycle = {"run_id": run_id, "decision": "accepted"}
    row = {"run_id": run_id, "proposal_id": proposal_id}
    if approval is not None:
        row["tl_approval"] = approval
    return cycle, {run_id: row}


def test_an_approval_that_names_its_own_proposal_is_green():
    cycle, entries = _accepted(approval="APPROVED:p4risk")
    assert crs._accepted_approval_unbound([cycle], entries) == []


def test_surrounding_whitespace_is_not_a_different_receipt():
    """The writer stores ``.strip()``-ed tokens; the reader must agree."""
    cycle, entries = _accepted(approval="  APPROVED:p4risk\n")
    assert crs._accepted_approval_unbound([cycle], entries) == []


def test_a_bare_proposal_id_is_reported():
    cycle, entries = _accepted(approval="p4risk")
    bad = crs._accepted_approval_unbound([cycle], entries)
    assert len(bad) == 1
    assert "APPROVED:p4risk" in bad[0]


def test_a_sibling_proposal_is_reported():
    cycle, entries = _accepted(proposal_id="p4risk", approval="APPROVED:l1perf")
    bad = crs._accepted_approval_unbound([cycle], entries)
    assert len(bad) == 1 and bad[0].startswith("130444:")


def test_a_prose_approval_is_reported():
    cycle, entries = _accepted(approval="yes")
    assert len(crs._accepted_approval_unbound([cycle], entries)) == 1


def test_a_missing_approval_is_reported():
    """Absent is not grandfathered: an accepted row must carry a receipt."""
    cycle, entries = _accepted()
    bad = crs._accepted_approval_unbound([cycle], entries)
    assert len(bad) == 1
    assert "not a string (NoneType" in bad[0]


def test_a_non_string_approval_is_reported_instead_of_crashing():
    cycle, entries = _accepted(approval=12)
    bad = crs._accepted_approval_unbound([cycle], entries)
    assert len(bad) == 1
    assert "not a string (int: 12)" in bad[0]


def test_a_non_string_proposal_id_cannot_borrow_a_receipt():
    cycle, entries = _accepted(proposal_id=None, approval="APPROVED:")
    assert len(crs._accepted_approval_unbound([cycle], entries)) == 1


def test_the_three_pre_contract_rows_are_grandfathered_by_run_id():
    entries = {
        "033005": {"run_id": "033005", "proposal_id": "runtime-threads-033005",
                   "tl_approval": "APPROVED_ONE"},
        "082254": {"run_id": "082254", "proposal_id": "sched-082254-callsite-rewrite",
                   "tl_approval": "sched-082254-callsite-rewrite"},
        "172002": {"run_id": "172002", "proposal_id": "lin-164007-kv-mirror-b8",
                   "tl_approval": "lin-164007-kv-mirror-b8"},
    }
    cycles = [{"run_id": run, "decision": "accepted"} for run in entries]
    assert crs._accepted_approval_unbound(cycles, entries) == []
    assert crs.APPROVAL_GRANDFATHERED == frozenset({"033005", "082254", "172002"})


def test_a_grandfathered_run_id_does_not_cover_a_different_row():
    """The set is by run_id, so a modern row cannot inherit the exemption."""
    cycle, entries = _accepted(run_id="130444", approval="APPROVED_ONE")
    assert len(crs._accepted_approval_unbound([cycle], entries)) == 1


def test_a_rejected_row_is_never_judged():
    cycles = [{"run_id": "132552", "decision": "rejected"}]
    entries = {"132552": {"run_id": "132552", "proposal_id": "l4risk",
                          "tl_approval": "APPROVED:l4risk"}}
    assert crs._accepted_approval_unbound(cycles, entries) == []


def test_the_reader_is_wired_into_the_release_report():
    source = (ROOT / "scripts/check_release_state.py").read_text()
    assert "bad_approval = _accepted_approval_unbound(cycles, entries)" in source
    assert "(not bad_approval," in source


def test_the_two_receipts_do_not_share_one_grandfather_set():
    """033005 fails approval while 091641 passes it: the sets must differ."""
    assert crs.APPROVAL_GRANDFATHERED != crs.SIGNOFF_GRANDFATHERED
    assert crs.APPROVAL_GRANDFATHERED < crs.SIGNOFF_GRANDFATHERED


def test_the_shared_accepted_fixture_is_a_row_the_writer_could_write():
    """The next gate bit must not have to discover this fixture the hard way.

    Twice now a new reader has made a field load-bearing and the *shared*
    fixture in ``tests/test_release_state.py`` turned out to be a row the writer
    (``record_ledger.py``) would have refused: 130444 needed ``tl_signoff``,
    this round needed ``tl_approval``.  Both times two unrelated cases went red
    for a reason that had nothing to do with the rule under test.  Pinning the
    fixture against the writer's own function here means the third reader fails
    in this module with a message that names the fixture, not in a case about
    stamps.
    """
    import importlib.util

    from scripts.record_ledger import approval_format_error

    spec = importlib.util.spec_from_file_location(
        "_release_state_fixture", ROOT / "tests" / "test_release_state.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    row = module.ACCEPTED
    assert approval_format_error(row["tl_approval"], row["proposal_id"]) is None

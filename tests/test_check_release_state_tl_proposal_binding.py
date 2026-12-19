"""A row that records which proposal the TL approved must record its own.

``tl_proposal_id`` is the legacy id half of the approval pair -- it sits beside
``tl_approval`` and, unlike it, had no reader at all.  Five archived rows carry
it, all ``rejected`` and all naming themselves, so the rule is free today; the
shape it forbids is a row certifying a foreign proposal as approved, which is
exactly what A220 guards on the decision file.  Nothing on the release path read
the ledger side until now.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _row(run_id="194116", proposal_id="runbook-7.3-summary-line", **extra):
    row = {"run_id": run_id, "proposal_id": proposal_id}
    row.update(extra)
    return {run_id: row}


def test_a_self_bound_row_is_green():
    rows = _row(tl_proposal_id="runbook-7.3-summary-line", tl_approved=True)
    assert crs._tl_proposal_unbound(rows) == []


def test_padding_is_tolerated_the_way_the_writer_strips_it():
    rows = _row(tl_proposal_id="  runbook-7.3-summary-line  ")
    assert crs._tl_proposal_unbound(rows) == []


def test_a_foreign_proposal_is_reported():
    rows = _row(tl_proposal_id="some-other-lane")
    problems = crs._tl_proposal_unbound(rows)
    assert len(problems) == 1
    assert "some-other-lane" in problems[0] and "194116" in problems[0]


def test_a_row_without_the_field_is_not_judged():
    assert crs._tl_proposal_unbound(_row()) == []


def test_a_non_string_id_is_reported_not_coerced():
    problems = crs._tl_proposal_unbound(_row(tl_proposal_id=12))
    assert len(problems) == 1 and "not a string (int: 12)" in problems[0]


def test_a_row_with_no_own_proposal_cannot_borrow_one():
    rows = _row(tl_proposal_id="anything")
    rows["194116"].pop("proposal_id")
    assert len(crs._tl_proposal_unbound(rows)) == 1


def test_the_id_alone_is_judged_so_the_boolean_is_not_required():
    """``tl_approved`` can be absent, false or prose: only the id carries a name."""
    assert crs._tl_proposal_unbound(_row(tl_proposal_id="runbook-7.3-summary-line",
                                         tl_approved=False)) == []


def test_the_reader_is_wired_into_the_release_report():
    source = (ROOT / "scripts/check_release_state.py").read_text()
    assert "bad_tlid = _tl_proposal_unbound(entries)" in source
    assert "(not bad_tlid," in source


def test_a_blank_id_does_not_equal_a_row_that_names_nothing():
    """``"" == ""`` switched the rule off when it was first written."""
    rows = _row(tl_proposal_id="   ")
    rows["194116"].pop("proposal_id")
    problems = crs._tl_proposal_unbound(rows)
    assert len(problems) == 1 and "blank" in problems[0]


def test_a_non_object_entry_is_reported_not_skipped():
    assert len(crs._tl_proposal_unbound({"194116": ["not", "a", "row"]})) == 1


def test_the_rule_survives_the_loader_it_runs_behind(tmp_path):
    """``main()`` reads rows through ``crs.load``; that shape must not absorb this.

    ``load`` maps a non-object to ``{}`` and leaves a dict as-is, so the rule has
    to be judged *after* that mapping -- the field survives it, and a row that
    names a foreign proposal is still reported.
    """
    import json

    path = tmp_path / "194116.json"
    path.write_text(json.dumps({"run_id": "194116",
                                "proposal_id": "runbook-7.3-summary-line",
                                "tl_proposal_id": "scheduler-stats-counters"}))
    rows = {"194116": crs.load(path)}
    problems = crs._tl_proposal_unbound(rows)
    assert len(problems) == 1 and "scheduler-stats-counters" in problems[0]

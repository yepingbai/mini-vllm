"""G5 is a receipt, and until now nothing on the release path replayed it.

``check_release_state.py`` re-derives ``G1_tests`` from the row's ``pytest.json``
and ``G2``/``G3``/``perf_index`` from the row's own numbers, because "the row's
own assertion is not evidence".  ``G5_review`` had no such reader: the writer
stores only ``bool(tl_signoff)`` and refuses a bad receipt at write time
(``record_ledger.signoff_format_error``), but a row that reached the archive some
other way -- hand-edited, truncated, copied from a sibling proposal -- was never
judged again.  These tests pin the reader that now replays the writer's rule.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _accepted(run_id="011820", proposal_id="P-0002", signoff=None):
    cycle = {"run_id": run_id, "decision": "accepted"}
    row = {"run_id": run_id, "proposal_id": proposal_id}
    if signoff is not None:
        row["tl_signoff"] = signoff
    return cycle, {run_id: row}


def test_an_accepted_row_whose_receipt_names_its_own_proposal_is_green():
    cycle, entries = _accepted(signoff="SIGNED:P-0002")
    assert crs._accepted_signoff_unbound([cycle], entries) == []


def test_a_receipt_that_is_not_a_token_is_reported():
    """"yes" is what a hand edit looks like; it was worth a G5 true."""
    cycle, entries = _accepted(signoff="yes")
    bad = crs._accepted_signoff_unbound([cycle], entries)
    assert len(bad) == 1
    assert bad[0].startswith("011820:")
    assert "SIGNED:P-0002" in bad[0]


def test_a_receipt_for_another_proposal_is_reported():
    """The defect the writer fixed at write time, now checked after the fact."""
    cycle, entries = _accepted(signoff="SIGNED:P-9999")
    bad = crs._accepted_signoff_unbound([cycle], entries)
    assert len(bad) == 1 and "SIGNED:P-0002" in bad[0]


def test_a_missing_receipt_is_reported():
    cycle, entries = _accepted()
    assert len(crs._accepted_signoff_unbound([cycle], entries)) == 1


def test_a_non_string_receipt_is_reported_instead_of_crashing():
    """``.strip()`` on an int is the shape a broken row actually carries."""
    cycle, entries = _accepted(signoff=12)
    bad = crs._accepted_signoff_unbound([cycle], entries)
    assert len(bad) == 1


def test_the_four_pre_contract_rows_are_grandfathered_by_run_id():
    """The writer's own docstring names exactly these four."""
    assert crs.SIGNOFF_GRANDFATHERED == frozenset({"033005", "082254", "091641", "172002"})
    for run_id in sorted(crs.SIGNOFF_GRANDFATHERED):
        cycle, entries = _accepted(run_id=run_id, proposal_id="x",
                                   signoff="approved pre-construction: ...")
        assert crs._accepted_signoff_unbound([cycle], entries) == []


def test_a_rejected_row_is_never_judged():
    """Only an accepted row claims a signature; the rest must stay silent."""
    cycle, entries = _accepted(signoff="")
    cycle["decision"] = "rejected"
    assert crs._accepted_signoff_unbound([cycle], entries) == []

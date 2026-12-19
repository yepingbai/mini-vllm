"""Which proposal approval a gate's decision record names.

``gates/<run_id>/proposals_decision.json`` records the TL's approval in one of
two shapes: the object key ``approved.id`` (the shape ``record_ledger`` writes)
and the string key ``approved_proposal`` (the shape the earlier era wrote, and
the one A220 already reads at ``check_evidence.py:27152``).  Three readers bind
a ledger row to that approval -- A17 in ``check_evidence``, the writer
``record_ledger`` and the publisher ``prelease_publish`` -- and each of them
read only ``approved.id``, so a row whose gate recorded the string key was
dropped *before* the comparison.  The citation was never checked and the
checker, the writer and the publisher all exited 0.

One rule, one implementation: every reader calls :func:`approved_id`.  The rule
lives here rather than in ``check_evidence`` so the ledger writer does not
depend on the 33k-line checker it feeds (importing that module costs ~46 ms of
the writer's 1.4 ms import and makes the writer unavailable whenever the checker
is), and rather than in ``ledger_integrity`` because that module owns one
different rule -- whether a row can be read at all.

The fallback is deliberately narrow.  ``approved_proposal`` is an id only when
it is shaped like *this* cycle's id (``<cycle>-<slug>``); the archive also holds
66 records whose ``approved_proposal`` is a prose sentence and 3 that name
another cycle's id, and none of those names this row's approval.  The object key
still wins whenever it carries an id, so no row that binds today can change
which approval it is bound to.
"""

from __future__ import annotations


def approved_id(decision, cycle: str) -> str | None:
    """The proposal id ``decision`` records as approved for ``cycle``, or ``None``."""
    approved = decision.get("approved")
    if isinstance(approved, dict):
        value = approved.get("id")
        if isinstance(value, str) and value:
            return value
        if approved:
            return None  # an object that names no id claims no approval
    elif approved:
        # A truthy non-object is the shape ``prelease_publish`` refuses outright
        # (its check runs before this resolver); for the other two it is "no
        # claim", which is what it was before the fallback existed.
        return None
    proposal = decision.get("approved_proposal")
    if isinstance(proposal, str) and proposal.startswith(f"{cycle}-"):
        return proposal
    return None

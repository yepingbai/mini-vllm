"""§7.9 of the runbook must describe the figures' x axis as it is *now*.

Cycle 152522 relabelled both trend figures: ``benchmarks/make_trend.py:125`` /
``:145`` write ``xlabel="ledger row #"`` and ``:127`` titles the page "by ledger row
(created_at order)", because the abscissa is ``xs = list(range(1, len(entries) + 1))``
(``:109``) -- the 1-based index of the row in ``load()``'s ``created_at`` order, not a
cycle number.

That section of ``docs/CYCLE_RUNBOOK.md`` is a *methodology* section, read in the present
tense ("实际画法在 ``benchmarks/make_trend.py``"), so a stale ``xlabel="cycle #"`` there is not
history, it is a false statement about the tool a reader is about to trust.

The rest of the runbook legitimately quotes ``cycle #`` while narrating what the old label
was (§7.433, §7.434), so this test scopes itself to the §7.9 slice instead of grepping the
whole file: a whole-file rule would either be satisfied by the narrating sections alone or
would force the history to be rewritten.
"""

from __future__ import annotations

import pathlib

RUNBOOK = pathlib.Path(__file__).resolve().parents[1] / "docs" / "CYCLE_RUNBOOK.md"


def _section_7_9(text: str) -> str:
    start = text.index("### 7.9 ")
    end = text.index("\n### ", start + 1)
    return text[start:end]


def test_section_7_9_names_the_current_axis_label() -> None:
    section = _section_7_9(RUNBOOK.read_text(encoding="utf-8"))
    assert 'xlabel="ledger row #"' in section, (
        "§7.9 must name the label make_trend.py actually writes today "
        '(xlabel="ledger row #"), or the methodology section is describing a figure '
        "that no longer exists"
    )


def test_section_7_9_marks_the_old_label_as_history() -> None:
    section = _section_7_9(RUNBOOK.read_text(encoding="utf-8"))
    for line in section.splitlines():
        if 'xlabel="cycle #"' in line:
            assert "152522 之前" in line, (
                "§7.9 may quote the old label only as history; a bare present-tense "
                f"claim about xlabel=\"cycle #\" is now false: {line!r}"
            )

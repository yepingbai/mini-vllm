"""The runbook's numbered headings are two schemes, and two numbers collide.

``docs/CYCLE_RUNBOOK.md`` is the cycle ledger and sections are cited by number
(``§7.553``, §7.384, ...).  Parsing it as one numbering space is wrong: the
file carries a modern depth-3 series (``### 7.553 ...``, 481 headings, numbered
7.1 to 7.554.1 and growing one or two per cycle) and an older depth-2 series
written ``## §7.399 ...`` (82 headings, numbered 7.319 to 7.457, a block
imported after the modern one).  Two numbers therefore exist twice -- 7.399 and
7.400 -- and a bare ``§7.399`` does not say which block it means.

That is not a defect to renumber: the modern block is append-only history and
the legacy block is a closed import, so renaming either would invalidate every
citation in the docs that resolve today.  It is a parser fact worth pinning,
because a reference checker that assumed one space first reported §7.384 as
missing and then reported the two collisions as duplicates, i.e. it produced
false findings in both directions.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNBOOK = ROOT / "docs" / "CYCLE_RUNBOOK.md"

# ``### 7.553 title`` and ``## §7.399 title`` are the two shapes in the file.
MODERN = re.compile(r"^###\s+([0-9]+(?:\.[0-9]+)*)\s", re.M)
LEGACY = re.compile(r"^##\s+§\s*([0-9]+(?:\.[0-9]+)*)\s", re.M)


def _ids(pattern):
    return pattern.findall(RUNBOOK.read_text(encoding="utf-8"))


def test_the_two_numbering_schemes_are_both_real():
    modern, legacy = _ids(MODERN), _ids(LEGACY)
    assert len(modern) > 400 and len(legacy) > 80
    # The modern series is the live one: its highest number is far above the
    # legacy import's highest, because every cycle appends to it.
    def top(ids):
        return max(tuple(int(p) for p in s.split(".")) for s in ids)

    assert top(modern) > top(legacy)


def test_exactly_two_numbers_exist_in_both_schemes():
    collisions = set(_ids(MODERN)) & set(_ids(LEGACY))
    assert collisions == {"7.399", "7.400"}


def test_neither_scheme_repeats_a_number_within_itself():
    for pattern in (MODERN, LEGACY):
        ids = _ids(pattern)
        assert len(ids) == len(set(ids)), pattern.pattern

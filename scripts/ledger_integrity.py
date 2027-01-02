"""Fail closed when an append-only ledger row cannot be read.

Every derived artifact (``PERF_TREND.md``, the dashboard, the sparkline, the
gate registry, the live boards and every ``versions/vNNN`` bundle) is rebuilt
from ``benchmarks/ledger/*.json``.  The ledger is append-only, so a row that is
truncated, hand-edited or only partially written is *corruption* -- not a cycle
that may quietly drop out of the history.  Each reader used to ``continue`` on
a bad row, which made one broken file shrink every artifact with exit 0 and no
message.

One integrity rule, one implementation: this module is the only place that
decides a row is usable, and every reader calls it.  A row must be readable
UTF-8 JSON, decode to an object, and carry a non-empty string ``run_id`` (the
key every derivation groups and names cycles by).  That is deliberately the
narrowest rule that still makes an unreadable row loud: the checks that matter
are "can it be read at all" and "can the cycle be identified at all", because
those are exactly the two conditions under which a reader used to drop it.
Violations raise :class:`LedgerIntegrityError` naming the offending path, before
the caller writes anything.
"""

from __future__ import annotations

import json
from pathlib import Path


class LedgerIntegrityError(RuntimeError):
    """A ledger row is unreadable, unparseable, or missing required fields."""


def _check(path: Path) -> dict:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        # The encoding is part of "can it be read at all".  read_text() with an
        # explicit encoding still raises UnicodeDecodeError, which is a
        # ValueError and not an OSError, so it escaped this guard as a bare
        # traceback with no path -- the one thing this module exists to replace.
        raise LedgerIntegrityError(f"ledger row {path} is unreadable: {exc}") from exc
    try:
        entry = json.loads(text)
    except ValueError as exc:
        raise LedgerIntegrityError(f"ledger row {path} is not valid JSON: {exc}") from exc
    if not isinstance(entry, dict):
        raise LedgerIntegrityError(
            f"ledger row {path} is not a JSON object (got {type(entry).__name__})"
        )
    run_id = entry.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        raise LedgerIntegrityError(f"ledger row {path} has no string run_id")
    return entry


def load_entries(ledger_dir: Path) -> list[dict]:
    """Every ledger row in filename order, or raise on the first bad one.

    The returned dicts are the decoded rows plus ``_path`` (the file name), the
    shape every reader already consumes.
    """
    entries: list[dict] = []
    for path in sorted(Path(ledger_dir).glob("*.json")):
        entry = _check(path)
        entry["_path"] = path.name
        entries.append(entry)
    return entries


def assert_intact(ledger_dir: Path) -> int:
    """Read-only preflight: number of rows, or raise before a publish starts."""
    return len(load_entries(ledger_dir))

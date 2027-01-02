"""Measure whether a relation holds across the archive's JSON records.

A candidate checker arm is only worth landing when the relation it states holds
in every record that states the field.  Measuring that has meant a throwaway
script per round; this tool does the counting instead, read-only, so a round can
decide in seconds whether a column is a contract, a grandfather set, or already
covered.

Usage:
    python scripts/probe_relation.py --glob PATH --field FIELD [--check KIND]
    python scripts/probe_relation.py --mine --glob PATH [--min-records N] [--unread]

``--glob`` is a shell-style pattern resolved from the repository root, ``--field``
is a dotted path inside each record (``proposals.record``, ``test_suite.artifact``),
and ``--check`` is one of:

    present          the field is not missing, null or blank (default)
    eq:VALUE         the field equals VALUE, compared as text
    contains:VALUE   the field is a list holding VALUE, or a string containing it
    int              the field is a whole number (bool is not a whole number here)
    member-of:FIELD  every element of this list is also in the record's FIELD list

With ``--unread`` the tool also greps the release checker for the field's own name
and reports how many lines already mention it, because a relation that is already
read is not a candidate no matter how cleanly it holds.

``--mine`` turns the tool around: instead of measuring one field the round already
guessed, it lists every leaf field the records under ``--glob`` state, how many
records state it, and how many checker lines name it, so the guesses come from the
archive rather than from memory.  ``--min-records`` hides one-off prose keys and
``--unread`` keeps only columns the checker never names -- the only ones that can
still be a fresh arm.

Output is one line per pattern of measurements -- records read, records stating
the field, records breaking the check, and a few breaking examples -- so the round
can quote the numbers instead of re-deriving them.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(path: Path):
    """Read one record; the archive also holds bare lists, not only objects."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def dig(record, field: str):
    """Follow a dotted path; return (found, value)."""
    node = record
    for part in field.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return False, None
    return True, node


def holds(value, check: str, record=None) -> bool:
    if check == "present":
        if isinstance(value, str):
            return bool(value.strip())
        return value is not None
    if check == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if check.startswith("eq:"):
        return str(value) == check[3:]
    if check.startswith("contains:"):
        needle = check[len("contains:"):]
        if isinstance(value, list):
            return needle in [str(item) for item in value]
        if isinstance(value, str):
            return needle in value
        return False
    if check.startswith("member-of:"):
        other = check[len("member-of:"):]
        found, target = dig(record, other)
        if not found or not isinstance(value, list) or not isinstance(target, list):
            return False
        allowed = {str(item) for item in target}
        return all(str(item) in allowed for item in value)
    raise SystemExit(f"unknown check: {check}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--glob", help="shell-style pattern, resolved from the repo root")
    parser.add_argument("--field", help="dotted path inside each record")
    parser.add_argument("--check", default="present", help="present, eq:, contains:, int, member-of:")
    parser.add_argument("--examples", type=int, default=3, help="breaking examples to name")
    parser.add_argument(
        "--unread",
        action="store_true",
        help="also report how many checker lines already mention the field",
    )
    parser.add_argument(
        "--mine",
        action="store_true",
        help="list every leaf field under --glob with its record count and checker mentions",
    )
    parser.add_argument("--min-records", type=int, default=1, help="with --mine, hide fields stated fewer times")
    args = parser.parse_args(argv)

    if args.mine:
        if not args.glob:
            parser.error("--mine needs --glob")
        return _mine(args)
    if not args.glob or not args.field:
        parser.error("--glob and --field are required unless --mine is given")

    paths = sorted(ROOT.glob(args.glob))
    read = stated = broken = 0
    examples: list[str] = []
    for path in paths:
        if not path.is_file():
            continue
        record = load(path)
        if record is None:
            continue
        read += 1
        found, value = dig(record, args.field)
        if not found or value is None:
            continue
        if isinstance(value, str) and not value.strip() and args.check == "present":
            continue
        stated += 1
        if not holds(value, args.check, record):
            broken += 1
            if len(examples) < args.examples:
                examples.append(_relative(path))

    print(f"read {read} record(s) matching {args.glob}")
    print(f"stated {args.field}: {stated}")
    print(f"broke {args.check}: {broken}")
    if examples:
        print("examples: " + ", ".join(examples))
    if args.unread:
        print(f"checker mentions of {args.field.split('.')[-1]}: {_checker_mentions(args.field)}")
    return 0


def _leaf_fields(record, prefix: str = ""):
    """Yield the dotted leaf paths of one record, so a mine can enumerate columns."""
    if isinstance(record, dict):
        for key, value in record.items():
            yield from _leaf_fields(value, f"{prefix}{key}.")
    else:
        yield prefix.rstrip(".")


def _mine(args) -> int:
    """Report every column under a pattern, with coverage and checker mentions."""
    counts: dict[str, int] = {}
    read = 0
    for path in sorted(ROOT.glob(args.glob)):
        if not path.is_file():
            continue
        record = load(path)
        if not isinstance(record, dict):
            continue
        read += 1
        for field in set(_leaf_fields(record)):
            counts[field] = counts.get(field, 0) + 1
    rows = [(field, count, _checker_mentions(field)) for field, count in counts.items()]
    rows = [row for row in rows if row[1] >= args.min_records]
    if args.unread:
        rows = [row for row in rows if row[2] == 0]
    rows.sort(key=lambda row: (-row[1], row[0]))
    print(f"read {read} record(s) matching {args.glob}")
    print(f"mined {len(counts)} leaf field(s); {len(rows)} shown at >= {args.min_records} record(s)"
          + (", checker never names" if args.unread else ""))
    for field, count, mentions in rows:
        print(f"{count:6d} {mentions:6d} {field}")
    return 0


def _checker_mentions(field: str) -> int:
    """Count the checker's lines that name the field, so a read column is not re-armed."""
    checker = ROOT / "scripts" / "check_release_state.py"
    try:
        text = checker.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return -1
    needle = field.split(".")[-1]
    return sum(1 for line in text.splitlines() if needle in line)


def _relative(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


if __name__ == "__main__":
    sys.exit(main())

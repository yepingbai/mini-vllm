#!/usr/bin/env python3
"""Report the G1 (unit-test) verdict that ``record_ledger.py`` cannot see.

``pytest.json`` ships in two shapes and the recorder reads only one of them.
The six dirs 104009/115006/125347/130009/131730 write ``{"passed": true}``;
every dir written since 104950 writes the *count* shape that the cycle actually
ships -- ``{"passed": 905, "failed": 1, "errors": 0, "result": "1 failed, 905
passed ..."}``.  ``record_ledger.tests_passed`` (``record_ledger.py:153-174``)
honours a ``bool`` and returns ``None`` for anything else, so for **98 of the
105** archived payloads it answers "not assessed" no matter what the counts say.
``None`` is legal for an accepted row (``record_ledger.py:301`` refuses only an
explicit ``False``), so a suite that says ``1 failed`` walks through the whole
acceptance chain as a green-or-blank square:

* ``record_ledger.py:301-305`` refuses ``accepted`` only on ``is False``;
* ``benchmarks/make_dashboard.py:145`` (the canonical ``accepted_cycle``) drops
  an accepted row only on an explicit ``G1_tests is False``;
* ``scripts/check_release_state.py:188`` asserts only that the *key* exists;
* ``benchmarks/results/versions/v008/manifest.json`` carries no ``gates`` key at
  all, so inside the immutable bundle the null is not even visible.

Measured on this tree: replaying the six real red payloads (104950, 105920,
110939, 112435, 113341, 114408 -- each ``failed: 1``) through
``tests_passed()`` returns ``None`` 6/6, and running the real CLI with 114408's
byte-identical ``pytest.json`` beside a passing comparison records
``decision: accepted`` / ``G1_tests: null`` with exit 0.

This script is the missing reader.  It derives the G1 verdict from the counts
*ahead of* (or independent of) the recorder and refuses the contradiction.

Two modes:

``check_g1_binding.py DIR [DIR ...]``
    prospective: one gate dir per cycle, exactly the directory about to be
    recorded.  No ``--since`` window and no date arithmetic, so the newest
    record cannot fall outside the scan.

``check_g1_binding.py``
    archive: every ``benchmarks/ledger/*.json`` row against its sibling
    evidence.  Exit 1 only for an *accepted* row whose G1 is not ``True`` while
    its evidence ships a ``pytest.json`` -- i.e. the row had the evidence and
    the reader threw it away.  The seven historical accepted rows (011820,
    031005, 040006, 042006, 044012, 081008, 20261130-004831) ship no evidence
    dir at all, so their ``null`` stays legal with no whitelist to rot; the six
    red rows above are ``rejected``, which is honest documentation, so they are
    reported, not refused.

Read-only: opens files, writes nothing.  Exit 1 on a refusal.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: ``(N failed`` / ``(N error`` in the prose ``result``/``summary`` line.
PROSE_FAILURE = re.compile(r"(\d+)\s+(?:failed|error)")


def derive(payload):
    """The G1 verdict the payload's own numbers state: True / False / None.

    A red count outranks a green flag: ``{"passed": true, "failed": 1}`` is a
    red suite whose own prose says so, and the recorder's ``isinstance(passed,
    bool)`` short-circuit is how that contradiction survives.  ``None`` means
    the payload really does not say (an empty/skipped stamp, or a count with no
    failure count and no prose).
    """
    if not isinstance(payload, dict):
        return None
    failed, errors = payload.get("failed"), payload.get("errors")
    for count in (failed, errors):
        if isinstance(count, int) and not isinstance(count, bool) and count > 0:
            return False
    prose = " ".join(str(payload.get(key) or "") for key in ("result", "summary"))
    match = PROSE_FAILURE.search(prose)
    if match and int(match.group(1)) > 0:
        return False
    passed = payload.get("passed")
    if isinstance(passed, bool):
        return passed
    if isinstance(passed, int):
        # The count shape.  ``passed == 0`` is a suite that certified nothing,
        # which is not the green square RELEASE_STANDARD section 2.1 asks for.
        if passed == 0:
            return False
        if failed not in (None, 0) or errors not in (None, 0):
            return None
        return True
    return None


def claims_pass(record) -> bool:
    """Does this evidence file assert a green cycle?"""
    if not isinstance(record, dict):
        return False
    if record.get("passed") is True:
        return True
    head = str(record.get("decision") or "").strip().lower()
    return head.startswith(("passed", "accepted"))


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def check_dir(gate_dir: Path) -> list:
    """Problems for one cycle dir: (level, code, message)."""
    payload_path = gate_dir / "pytest.json"
    payload = _load(payload_path)
    if not isinstance(payload, dict):
        return []  # no artifact: honestly not assessed, exactly like the recorder
    verdict = derive(payload)
    record = _load(gate_dir / "comparison.json") or _load(gate_dir / "gate.json") \
        or _load(gate_dir / "no_gate.json") or {}
    name = gate_dir.name
    problems = []
    if verdict is False:
        problems.append(("ERROR", "G1-red-suite",
                         f"{name}: pytest.json states a red suite "
                         f"(passed={payload.get('passed')!r}, "
                         f"failed={payload.get('failed')!r}, "
                         f"errors={payload.get('errors')!r}, "
                         f"result={str(payload.get('result') or payload.get('summary') or '')[:64]!r}) "
                         f"but record_ledger.py:153-174 reads only a bool and would "
                         f"record G1_tests=null"))
        if claims_pass(record):
            problems.append(("ERROR", "G1-red-claimed-pass",
                             f"{name}: the evidence claims a green cycle while its "
                             f"own pytest.json says {payload.get('failed')} failed"))
    elif verdict is None and isinstance(payload.get("passed"), int):
        problems.append(("ERROR", "G1-unreadable-counts",
                         f"{name}: count payload {payload.get('passed')!r} passed with "
                         f"failed={payload.get('failed')!r}/errors={payload.get('errors')!r} "
                         f"and no prose: G1 would be recorded null"))
    return problems


def archive(ledger_dir: Path, gates_dir: Path) -> list:
    problems = []
    for row_path in sorted(ledger_dir.glob("*.json")):
        entry = _load(row_path)
        if not isinstance(entry, dict) or entry.get("decision") != "accepted":
            continue
        run_id = str(entry.get("run_id") or row_path.stem)
        recorded = (entry.get("gates") or {}).get("G1_tests")
        if recorded is True:
            continue
        evidence = gates_dir / run_id / "pytest.json"
        if not evidence.exists():
            continue  # no artifact: null is honest (the seven 0118xx-era rows)
        payload = _load(evidence)
        verdict = derive(payload)
        problems.append(("ERROR", "G1-accepted-unbound",
                         f"{run_id}: decision=accepted but G1_tests={recorded!r} "
                         f"while {evidence} ships a pytest.json whose own verdict is "
                         f"{verdict!r} (passed={payload.get('passed')!r}, "
                         f"failed={payload.get('failed')!r})"))
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="*", help="gate dirs (prospective mode)")
    parser.add_argument("--root", default=str(ROOT), help="repository root")
    parser.add_argument("--ledger-dir", default="", help="default <root>/benchmarks/ledger")
    parser.add_argument("--gates-dir", default="", help="default <root>/benchmarks/results/gates")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    ledger = Path(args.ledger_dir) if args.ledger_dir else root / "benchmarks/ledger"
    gates = Path(args.gates_dir) if args.gates_dir else root / "benchmarks/results/gates"

    if args.paths:
        problems, scanned = [], 0
        for raw in args.paths:
            directory = Path(raw)
            if not directory.is_dir():
                problems.append(("ERROR", "G1-dir-missing", f"{raw!r} is not a directory"))
                continue
            scanned += 1
            problems.extend(check_dir(directory))
        print(f"scanned {scanned} gate dir(s)")
    else:
        problems = archive(ledger, gates)
        rows = len(list(ledger.glob("*.json")))
        red = sum(1 for d in gates.glob("*/pytest.json")
                  if derive(_load(d)) is False)
        print(f"scanned {rows} ledger row(s); {red} gate dir(s) ship a red suite; "
              f"{sum(1 for d in gates.glob('*/pytest.json') if isinstance(_load(d) or {}, dict))} "
              f"pytest.json payload(s) read")

    for level, code, message in sorted(problems, key=lambda p: p[1]):
        print(f"  {level:5s} {code:22s} {message}")
    hard = [p for p in problems if p[0] == "ERROR"]
    print(f"\nRESULT: " + (f"FAIL ({len(hard)} problem(s))" if hard else "PASS"))
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())

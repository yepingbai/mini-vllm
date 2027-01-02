"""A ledger row's ``kind`` says which artifact its run wrote; nothing read it.

1244 rows say ``no_gate``, 65 say ``gate_comparison``, 79 predate the field.
The evidence walk keys off ``gate_artifact`` and whichever file exists, so a row
labelled one way and a directory holding the other stayed green in both readers.
These pins hold the two spellings and the contradiction check -- not a presence
check, which would red the 31 ``gate_comparison`` runs whose directory was never
kept and the 79 rows that carry no kind at all.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _write(root, run, row, *, artifacts=()):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps(row))
    for name in artifacts:
        gate = Path(root) / "benchmarks" / "results" / "gates" / run
        gate.mkdir(parents=True, exist_ok=True)
        (gate / name).write_text("{}")


def _check(root):
    entries = {}
    for path in sorted((Path(root) / "benchmarks" / "ledger").glob("*.json")):
        entries[path.stem] = json.loads(path.read_text())
    return crs._ledger_kind_unbound(root, entries)


def test_no_gate_row_beside_its_own_artifact_is_green(tmp_path):
    _write(tmp_path, "120000", {"kind": "no_gate"}, artifacts=["no_gate.json"])
    assert _check(tmp_path) == []


def test_gate_comparison_row_beside_gate_json_is_green(tmp_path):
    _write(tmp_path, "120001", {"kind": "gate_comparison"}, artifacts=["gate.json"])
    assert _check(tmp_path) == []


def test_gate_comparison_row_with_no_directory_is_green(tmp_path):
    _write(tmp_path, "120002", {"kind": "gate_comparison"})
    assert _check(tmp_path) == []


def test_no_gate_row_beside_a_merged_gate_json_is_red(tmp_path):
    _write(tmp_path, "120003", {"kind": "no_gate"}, artifacts=["gate.json"])
    problems = _check(tmp_path)
    assert len(problems) == 1 and "no_gate" in problems[0] and "gate.json" in problems[0]


def test_gate_comparison_row_beside_no_gate_json_is_red(tmp_path):
    _write(tmp_path, "120004", {"kind": "gate_comparison"}, artifacts=["no_gate.json"])
    problems = _check(tmp_path)
    assert len(problems) == 1 and "gate_comparison" in problems[0]


def test_a_third_spelling_is_red(tmp_path):
    _write(tmp_path, "120005", {"kind": "gate"})
    problems = _check(tmp_path)
    assert len(problems) == 1 and "'gate'" in problems[0]


def test_a_non_string_kind_is_red(tmp_path):
    _write(tmp_path, "120006", {"kind": 7})
    problems = _check(tmp_path)
    assert len(problems) == 1 and "not a string" in problems[0]


def test_a_row_without_kind_is_not_judged(tmp_path):
    _write(tmp_path, "120007", {"decision": "rejected"})
    assert _check(tmp_path) == []


def test_an_explicit_null_kind_is_the_second_spelling_of_absence(tmp_path):
    _write(tmp_path, "120008", {"kind": None})
    assert _check(tmp_path) == []


def test_the_real_archive_agrees_with_itself():
    entries = {}
    for path in sorted((ROOT / "benchmarks" / "ledger").glob("*.json")):
        entries[path.stem] = json.loads(path.read_text())
    assert crs._ledger_kind_unbound(ROOT, entries) == []


def test_the_reader_actually_walked_the_two_vocabularies():
    """A reader that skipped everything would pass the test above."""
    entries = {}
    for path in sorted((ROOT / "benchmarks" / "ledger").glob("*.json")):
        entries[path.stem] = json.loads(path.read_text())
    kinds = [row.get("kind") for row in entries.values()]
    assert kinds.count("no_gate") > 1200
    assert kinds.count("gate_comparison") > 60
    assert kinds.count(None) > 70

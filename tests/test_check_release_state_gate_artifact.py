"""Every row's pointer to its own evidence must resolve; only accepted rows were read.

1292 rows cite a path under ``benchmarks/results/gates/``, one cites the tree by
absolute path, 95 predate the field, and two cite ``/tmp`` (124848, 130141).
``_accepted_test_evidence_unbound`` follows the field on accepted rows only, so
every rejected row's citation has been unchecked -- and the two ``/tmp`` rows are
the proof that the pointer can dangle.  These pins hold the resolution rule, the
containment rule that keeps a citation from naming a file outside the archive,
and the two grandfathered rows.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _row(root, run, cited, *, exists=True):
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps({"run_id": run, "gate_artifact": cited}))
    if exists and isinstance(cited, str) and not Path(cited).is_absolute():
        target = Path(root) / cited
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("{}")


def _check(root):
    entries = {}
    for path in sorted((Path(root) / "benchmarks" / "ledger").glob("*.json")):
        entries[path.stem] = json.loads(path.read_text())
    return crs._gate_artifact_unbound(root, entries)


def test_an_existing_relative_citation_is_green(tmp_path):
    _row(tmp_path, "120000", "benchmarks/results/gates/120000/no_gate.json")
    assert _check(tmp_path) == []


def test_a_missing_citation_dangles(tmp_path):
    _row(tmp_path, "120001", "benchmarks/results/gates/120001/no_gate.json", exists=False)
    problems = _check(tmp_path)
    assert len(problems) == 1 and "dangles" in problems[0]


def test_a_row_without_the_field_is_not_judged(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "120002.json").write_text(json.dumps({"run_id": "120002"}))
    assert _check(tmp_path) == []


def test_a_null_field_is_not_judged(tmp_path):
    ledger = Path(tmp_path) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "120003.json").write_text(json.dumps({"gate_artifact": None}))
    assert _check(tmp_path) == []


def test_a_blank_field_cites_no_evidence(tmp_path):
    _row(tmp_path, "120004", "   ", exists=False)
    problems = _check(tmp_path)
    assert len(problems) == 1 and "blank" in problems[0]


def test_a_non_string_is_red(tmp_path):
    _row(tmp_path, "120005", 7, exists=False)
    problems = _check(tmp_path)
    assert len(problems) == 1 and "not a path string" in problems[0]


def test_a_citation_that_escapes_the_archive_is_red(tmp_path):
    outside = Path(tmp_path).parent / "outside-evidence.json"
    outside.write_text("{}")
    _row(tmp_path, "120006", str(outside), exists=False)
    problems = _check(tmp_path)
    assert len(problems) == 1 and "outside the archive" in problems[0]


def test_a_traversal_citation_is_red(tmp_path):
    _row(tmp_path, "120007", "../outside-evidence.json", exists=False)
    problems = _check(tmp_path)
    assert len(problems) == 1 and "outside the archive" in problems[0]


def test_an_absolute_citation_inside_the_archive_is_green(tmp_path):
    target = Path(tmp_path) / "benchmarks" / "results" / "gates" / "120008" / "no_gate.json"
    target.parent.mkdir(parents=True)
    target.write_text("{}")
    _row(tmp_path, "120008", str(target), exists=False)
    assert _check(tmp_path) == []


def test_the_two_tmp_rows_are_grandfathered_by_run_id(tmp_path):
    _row(tmp_path, "124848", "/tmp/gate124848/comparison.json", exists=False)
    _row(tmp_path, "130141", "/tmp/gate130141/comparison.json", exists=False)
    assert _check(tmp_path) == []
    assert crs.GATE_ARTIFACT_GRANDFATHERED == frozenset({"124848", "130141"})


def test_the_real_archive_resolves_every_citation():
    assert crs._gate_artifact_unbound(ROOT, _real_entries()) == []


def _real_entries():
    entries = {}
    for path in sorted((ROOT / "benchmarks" / "ledger").glob("*.json")):
        entries[path.stem] = json.loads(path.read_text())
    return entries


def test_the_reader_actually_walked_the_citations():
    """A reader that returned [] without looking would pass the test above."""
    entries = _real_entries()
    cited = [row.get("gate_artifact") for row in entries.values()
             if isinstance(row.get("gate_artifact"), str)]
    assert len(cited) > 1280
    assert sum(1 for c in cited if c.startswith("/")) == 3

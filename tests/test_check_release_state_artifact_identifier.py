"""An artifact must name the run whose directory it sits in, and nothing checked.

1315 gate artifacts stamp ``cycle`` and/or ``run_id``; the readers took receipts,
verdicts and changed files out of them and never compared the identifier with the
directory.  An artifact copied into a neighbour's directory would answer
questions as that neighbour -- the same failure class as the six receipts copied
from neighbouring cycles.  Five of the 1315 agree numerically rather than
textually (``run_id: 2`` in 000002 and four bare integers), so the pins hold the
value comparison and the type drift that comes with it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _artifact(root, run, body, *, name="no_gate.json"):
    gate = Path(root) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(body))


def test_an_artifact_naming_its_own_directory_is_green(tmp_path):
    _artifact(tmp_path, "120000", {"cycle": "120000", "run_id": "120000"})
    assert crs._artifact_identifier_unbound(tmp_path) == []


def test_a_foreign_run_id_is_red(tmp_path):
    _artifact(tmp_path, "120001", {"run_id": "120002"})
    problems = crs._artifact_identifier_unbound(tmp_path)
    assert len(problems) == 1 and "120002" in problems[0]


def test_a_foreign_cycle_is_red(tmp_path):
    _artifact(tmp_path, "120003", {"cycle": "120004"})
    problems = crs._artifact_identifier_unbound(tmp_path)
    assert len(problems) == 1 and "120004" in problems[0]


def test_an_integer_spelling_of_the_same_run_is_green(tmp_path):
    _artifact(tmp_path, "234625", {"run_id": 234625})
    assert crs._artifact_identifier_unbound(tmp_path) == []


def test_leading_zeros_are_a_spelling_not_a_different_run(tmp_path):
    _artifact(tmp_path, "000002", {"run_id": 2})
    assert crs._artifact_identifier_unbound(tmp_path) == []


def test_the_five_numeric_drift_pairs_are_the_known_population():
    pairs = {"000002": {"run_id": 2},
             "204130": {"cycle": 204130},
             "205315": {"cycle": 205315},
             "234625": {"run_id": 234625},
             "235159": {"run_id": 235159}}
    for run, body in pairs.items():
        path = ROOT / "benchmarks" / "results" / "gates" / run / "no_gate.json"
        record = json.loads(path.read_text())
        for field, value in body.items():
            assert record[field] == value


def test_an_artifact_with_no_identifier_is_not_judged(tmp_path):
    _artifact(tmp_path, "120005", {"decision": "rejected"})
    assert crs._artifact_identifier_unbound(tmp_path) == []


def test_a_suffixed_run_directory_compares_as_text(tmp_path):
    _artifact(tmp_path, "171001-r5", {"cycle": "171001-r5"})
    assert crs._artifact_identifier_unbound(tmp_path) == []
    _artifact(tmp_path, "173001-r4", {"cycle": "173001-r5"})
    problems = crs._artifact_identifier_unbound(tmp_path)
    assert len(problems) == 1 and "173001-r5" in problems[0]


def test_a_boolean_is_not_an_identifier(tmp_path):
    _artifact(tmp_path, "120006", {"cycle": True})
    problems = crs._artifact_identifier_unbound(tmp_path)
    assert len(problems) == 1 and "not a run identifier" in problems[0]


def test_a_list_is_not_an_identifier(tmp_path):
    _artifact(tmp_path, "120007", {"run_id": ["120007"]})
    problems = crs._artifact_identifier_unbound(tmp_path)
    assert len(problems) == 1 and "not a run identifier" in problems[0]


def test_a_gate_json_is_read_as_well_as_a_no_gate_json(tmp_path):
    _artifact(tmp_path, "120008", {"cycle": "110008"}, name="gate.json")
    problems = crs._artifact_identifier_unbound(tmp_path)
    assert len(problems) == 1 and "120008" in problems[0]


def test_the_real_archive_names_its_own_directories():
    assert crs._artifact_identifier_unbound(ROOT) == []


def test_the_reader_actually_walked_the_identifiers():
    """A reader that never loaded a record would pass the test above."""
    gates = ROOT / "benchmarks" / "results" / "gates"
    stamped = 0
    for path in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        record = json.loads(path.read_text())
        if record.get("cycle") is not None or record.get("run_id") is not None:
            stamped += 1
    assert stamped > 1300

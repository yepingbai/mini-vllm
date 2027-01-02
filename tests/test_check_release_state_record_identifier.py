"""The suite and proposal records must name their own run too.

The artifact binding reads ``no_gate.json``/``gate.json``; a run directory holds
three more records that stamp the same identifier -- the cited suite and the two
proposal files -- and those shapes were unread.  249 suites, 237 proposal files
and 767 decision files stamp ``cycle``/``run_id`` and every one denotes its own
directory, three of them numerically; the pins hold the value comparison, the
absences (1066/11/211 records that predate the key) and the non-identifier types.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _record(root, run, body, *, name="pytest.json"):
    gate = Path(root) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / name).write_text(json.dumps(body))


def test_a_suite_naming_its_own_run_is_green(tmp_path):
    _record(tmp_path, "120000", {"cycle": "120000", "run_id": "120000"})
    assert crs._record_identifier_unbound(tmp_path) == []


def test_a_foreign_suite_identifier_is_red(tmp_path):
    _record(tmp_path, "120001", {"cycle": "120002"})
    problems = crs._record_identifier_unbound(tmp_path)
    assert len(problems) == 1 and "120002" in problems[0]


def test_the_proposal_files_are_read_too(tmp_path):
    _record(tmp_path, "120003", {}, name="proposals.json")
    _record(tmp_path, "120003", {"run_id": "120004"}, name="proposals_decision.json")
    problems = crs._record_identifier_unbound(tmp_path)
    assert len(problems) == 1 and "proposals_decision.json" in problems[0]


def test_a_numeric_spelling_of_the_same_run_is_green(tmp_path):
    _record(tmp_path, "000002", {"run_id": 2})
    assert crs._record_identifier_unbound(tmp_path) == []


def test_a_record_without_an_identifier_is_not_judged(tmp_path):
    _record(tmp_path, "120005", {"passed": 12})
    assert crs._record_identifier_unbound(tmp_path) == []


def test_a_boolean_identifier_is_reported(tmp_path):
    _record(tmp_path, "120006", {"cycle": True})
    problems = crs._record_identifier_unbound(tmp_path)
    assert len(problems) == 1 and "not a run identifier" in problems[0]


def test_a_list_identifier_is_reported(tmp_path):
    _record(tmp_path, "120007", {"run_id": ["120007"]})
    assert len(crs._record_identifier_unbound(tmp_path)) == 1


def test_the_gate_artifacts_are_not_read_by_this_arm(tmp_path):
    _record(tmp_path, "120008", {"run_id": "999999"}, name="no_gate.json")
    assert crs._record_identifier_unbound(tmp_path) == []


def test_the_numeric_suite_agreement_is_the_known_population():
    found = []
    for path in sorted((ROOT / "benchmarks/results/gates").glob("*/pytest.json")):
        record = json.loads(path.read_text())
        for field in ("cycle", "run_id"):
            stated = record.get(field)
            if isinstance(stated, int) and not isinstance(stated, bool):
                found.append((path.parent.name, field, stated))
    assert len(found) == 3


def test_the_stamped_populations_are_the_known_census():
    counts = {}
    for shape in crs.RECORD_SHAPES:
        stamped = 0
        for path in sorted((ROOT / "benchmarks/results/gates").glob(f"*/{shape}")):
            record = json.loads(path.read_text())
            if "cycle" in record or "run_id" in record:
                stamped += 1
        counts[shape] = stamped
    # A floor, not an equality: every published round adds one record of each
    # shape to the tree this arm reads, so an exact pin would go red on the next
    # cycle's own artifacts.  The census that the runbook records is the floor.
    assert counts["pytest.json"] >= 249
    assert counts["proposals.json"] >= 237
    assert counts["proposals_decision.json"] >= 767


def test_the_real_archive_is_green():
    assert crs._record_identifier_unbound(ROOT) == []


def test_the_arm_is_wired_into_the_check_list():
    source = (ROOT / "scripts" / "check_release_state.py").read_text()
    assert "bad_record_id" in source
    assert "_record_identifier_unbound" in source

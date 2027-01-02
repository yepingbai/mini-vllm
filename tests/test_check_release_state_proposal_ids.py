"""Two proposals in one file cannot share an id.

297 proposal files state string ids and none repeats one.  The pins hold
distinct ids green, a repeat red, and the prose shapes unjudged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _write(root, run, payload):
    gate = Path(root) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps(payload))


def test_distinct_ids_are_green(tmp_path):
    _write(tmp_path, "120000", {"proposals": [
        {"id": "a", "status": "approved"}, {"id": "b", "status": "rejected"}]})
    assert crs._proposal_ids_unique_unbound(tmp_path) == []


def test_a_repeated_id_is_red(tmp_path):
    _write(tmp_path, "120001", {"proposals": [
        {"id": "a", "status": "approved"}, {"id": "a", "status": "rejected"}]})
    problems = crs._proposal_ids_unique_unbound(tmp_path)
    assert len(problems) == 1 and "repeats" in problems[0]


def test_the_problem_names_the_repeated_id(tmp_path):
    _write(tmp_path, "120002", {"proposals": [{"id": "lane-x"}, {"id": "lane-x"}]})
    assert "lane-x" in crs._proposal_ids_unique_unbound(tmp_path)[0]


def test_a_third_use_is_still_one_problem(tmp_path):
    _write(tmp_path, "120003", {"proposals": [{"id": "a"}, {"id": "a"}, {"id": "a"}]})
    assert len(crs._proposal_ids_unique_unbound(tmp_path)) == 1


def test_two_repeated_ids_are_named_together(tmp_path):
    _write(tmp_path, "120004", {"proposals": [
        {"id": "a"}, {"id": "a"}, {"id": "b"}, {"id": "b"}]})
    problem = crs._proposal_ids_unique_unbound(tmp_path)[0]
    assert "a" in problem and "b" in problem


def test_entries_without_ids_are_not_judged(tmp_path):
    _write(tmp_path, "120005", {"proposals": ["lane one", "lane one"]})
    assert crs._proposal_ids_unique_unbound(tmp_path) == []


def test_a_non_string_id_is_not_judged(tmp_path):
    _write(tmp_path, "120006", {"proposals": [{"id": 1}, {"id": "1"}]})
    assert crs._proposal_ids_unique_unbound(tmp_path) == []


def test_a_list_body_is_not_judged(tmp_path):
    # ``load`` reports a non-dict document as {}, the contract every arm has.
    _write(tmp_path, "120007", [{"id": "a"}, {"id": "a"}])
    assert crs._proposal_ids_unique_unbound(tmp_path) == []


def test_a_dict_without_a_proposals_list_is_not_judged(tmp_path):
    _write(tmp_path, "120008", {"lanes": [{"id": "a"}, {"id": "a"}]})
    assert crs._proposal_ids_unique_unbound(tmp_path) == []


def test_a_run_without_a_proposal_file_is_not_judged(tmp_path):
    (Path(tmp_path) / "benchmarks" / "results" / "gates" / "120009").mkdir(parents=True)
    assert crs._proposal_ids_unique_unbound(tmp_path) == []


def test_the_real_archive_is_green():
    assert crs._proposal_ids_unique_unbound(ROOT) == []


def test_the_archive_states_distinct_ids():
    counted = 0
    for path in (ROOT / "benchmarks/results/gates").glob("*/proposals.json"):
        payload = json.loads(path.read_text())
        entries = payload if isinstance(payload, list) else payload.get("proposals")
        if not isinstance(entries, list):
            continue
        ids = [e.get("id") for e in entries
               if isinstance(e, dict) and isinstance(e.get("id"), str)]
        if ids:
            counted += 1
            assert len(ids) == len(set(ids)), path
    assert counted >= 280


def test_the_arm_is_wired_into_the_check_list():
    source = (ROOT / "scripts" / "check_release_state.py").read_text()
    assert "bad_proposal_ids" in source

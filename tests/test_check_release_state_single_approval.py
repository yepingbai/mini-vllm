"""A round approves at most one proposal.

63 proposal files give their entries a status and 62 mark exactly one approved
(one marks none); no file marks two.  The pins hold one approval green, two
red, and the prose shapes unjudged.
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


def test_one_approval_is_green(tmp_path):
    _write(tmp_path, "120000", {"proposals": [
        {"id": "a", "status": "approved"}, {"id": "b", "status": "rejected"}]})
    assert crs._proposals_single_approval_unbound(tmp_path) == []


def test_no_approval_is_green(tmp_path):
    _write(tmp_path, "120001", {"proposals": [
        {"id": "a", "status": "rejected"}, {"id": "b", "status": "deferred"}]})
    assert crs._proposals_single_approval_unbound(tmp_path) == []


def test_two_approvals_are_red(tmp_path):
    _write(tmp_path, "120002", {"proposals": [
        {"id": "a", "status": "approved"}, {"id": "b", "status": "approved"}]})
    problems = crs._proposals_single_approval_unbound(tmp_path)
    assert len(problems) == 1 and "marks 2" in problems[0]


def test_the_bad_entry_names_both_ids(tmp_path):
    _write(tmp_path, "120003", {"proposals": [
        {"id": "alpha", "status": "approved"}, {"id": "beta", "status": "approved"}]})
    problem = crs._proposals_single_approval_unbound(tmp_path)[0]
    assert "alpha" in problem and "beta" in problem


def test_a_bare_list_body_is_not_judged(tmp_path):
    # ``load`` returns {} for a non-dict document, so a list-shaped proposal
    # file never reaches this arm -- the same contract every other reader has.
    _write(tmp_path, "120004", [
        {"id": "a", "status": "approved"}, {"id": "b", "status": "approved"}])
    assert crs._proposals_single_approval_unbound(tmp_path) == []


def test_a_dict_body_without_a_proposals_list_is_not_judged(tmp_path):
    _write(tmp_path, "120005", {"round": "prose", "lanes": [{"id": "a", "status": "approved"}]})
    assert crs._proposals_single_approval_unbound(tmp_path) == []


def test_entries_without_status_are_not_judged(tmp_path):
    _write(tmp_path, "120006", {"proposals": ["lane one says x", "lane two says y"]})
    assert crs._proposals_single_approval_unbound(tmp_path) == []


def test_a_status_less_prose_body_is_not_judged(tmp_path):
    _write(tmp_path, "120007", {"round": "prose only", "proposals": "eight lanes agreed"})
    assert crs._proposals_single_approval_unbound(tmp_path) == []


def test_a_run_without_a_proposal_file_is_not_judged(tmp_path):
    (Path(tmp_path) / "benchmarks" / "results" / "gates" / "120008").mkdir(parents=True)
    assert crs._proposals_single_approval_unbound(tmp_path) == []


def test_a_non_string_status_is_not_judged(tmp_path):
    _write(tmp_path, "120009", {"proposals": [
        {"id": "a", "status": "approved"}, {"id": "b", "status": ["approved", "deferred"]}]})
    assert crs._proposals_single_approval_unbound(tmp_path) == []


def test_the_real_archive_is_green():
    assert crs._proposals_single_approval_unbound(ROOT) == []


def test_the_archive_marks_one_approval_per_round():
    counted = []
    for path in (ROOT / "benchmarks/results/gates").glob("*/proposals.json"):
        payload = json.loads(path.read_text())
        entries = payload if isinstance(payload, list) else payload.get("proposals")
        if not isinstance(entries, list):
            continue
        statuses = [e.get("status") for e in entries
                    if isinstance(e, dict) and isinstance(e.get("status"), str)]
        if statuses:
            counted.append(statuses.count("approved"))
    assert len(counted) >= 55
    assert max(counted) <= 1


def test_the_arm_is_wired_into_the_check_list():
    source = (ROOT / "scripts" / "check_release_state.py").read_text()
    assert "bad_single_approval" in source

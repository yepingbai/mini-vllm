"""A decision may only name proposals its own proposals file lists.

65 run directories give their proposals ids and every id a decision approves or
rejects is a member of that list, so the arm is free today; what it forbids is an
approval no lane ever proposed.  144 directories keep the proposal file as prose
without ids, and their decisions name ids the file never spells -- a vocabulary
difference the pins hold unjudged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _run(root, run, proposals, decision):
    gate = Path(root) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps(proposals))
    (gate / "proposals_decision.json").write_text(json.dumps(decision))


def test_a_member_approval_is_green(tmp_path):
    _run(tmp_path, "120000",
         {"proposals": [{"id": "a", "status": "approved"}]},
         {"approved": {"id": "a"}})
    assert crs._decision_membership_unbound(tmp_path) == []


def test_an_invented_approval_is_red(tmp_path):
    _run(tmp_path, "120001",
         {"proposals": [{"id": "a", "status": "approved"}]},
         {"approved": {"id": "b"}})
    problems = crs._decision_membership_unbound(tmp_path)
    assert len(problems) == 1 and "approves 'b'" in problems[0]


def test_an_invented_rejection_is_red(tmp_path):
    _run(tmp_path, "120002",
         {"proposals": [{"id": "a"}]},
         {"approved": {"id": "a"}, "rejected": [{"id": "ghost"}]})
    problems = crs._decision_membership_unbound(tmp_path)
    assert len(problems) == 1 and "rejects 'ghost'" in problems[0]


def test_a_rejection_that_is_a_member_is_green(tmp_path):
    _run(tmp_path, "120003",
         {"proposals": [{"id": "a"}, {"id": "b"}]},
         {"approved": {"id": "a"}, "rejected": [{"id": "b"}]})
    assert crs._decision_membership_unbound(tmp_path) == []


def test_a_prose_proposals_file_is_not_judged(tmp_path):
    _run(tmp_path, "120004",
         {"proposals": ["a lane's prose proposal"]},
         {"approved": {"id": "whatever"}})
    assert crs._decision_membership_unbound(tmp_path) == []


def test_a_proposals_file_without_ids_is_not_judged(tmp_path):
    _run(tmp_path, "120005",
         {"proposals": [{"title": "no id here"}]},
         {"approved": {"id": "whatever"}})
    assert crs._decision_membership_unbound(tmp_path) == []


def test_a_decision_with_no_approved_member_is_green(tmp_path):
    _run(tmp_path, "120006",
         {"proposals": [{"id": "a"}]},
         {"approved": None})
    assert crs._decision_membership_unbound(tmp_path) == []


def test_a_decision_without_a_proposals_file_is_not_judged(tmp_path):
    gate = Path(tmp_path) / "benchmarks" / "results" / "gates" / "120007"
    gate.mkdir(parents=True)
    (gate / "proposals_decision.json").write_text(json.dumps({"approved": {"id": "ghost"}}))
    assert crs._decision_membership_unbound(tmp_path) == []


def test_a_rejected_entry_that_is_not_a_dict_is_skipped(tmp_path):
    _run(tmp_path, "120008",
         {"proposals": [{"id": "a"}]},
         {"approved": {"id": "a"}, "rejected": ["prose", {"id": "a"}]})
    assert crs._decision_membership_unbound(tmp_path) == []


def test_the_stamped_population_is_the_known_census():
    judged = 0
    for path in sorted((ROOT / "benchmarks/results/gates").glob("*/proposals.json")):
        decision = path.parent / "proposals_decision.json"
        if not decision.exists():
            continue
        proposals = json.loads(path.read_text())
        entries = proposals.get("proposals") if isinstance(proposals, dict) else None
        if not isinstance(entries, list):
            continue
        if any(isinstance(e, dict) and isinstance(e.get("id"), str) for e in entries):
            judged += 1
    assert judged >= 65


def test_the_real_archive_is_green():
    assert crs._decision_membership_unbound(ROOT) == []


def test_the_arm_is_wired_into_the_check_list():
    source = (ROOT / "scripts" / "check_release_state.py").read_text()
    assert "bad_membership" in source

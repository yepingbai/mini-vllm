"""A18: the TL's decision record must describe the artifact it approved.

A17 binds a *row* to its approval.  The second document in the same gate
directory was never read against anything: ``proposals_decision.json`` freezes
the base commit, the branch, the approved proposal id, the lanes filed and how
many lanes there were, and the gate artifact beside it (``no_gate.json`` or
``comparison.json``) restates that shape from the other side.  Neither file is
written by the other's code, so a decision record could name eight filed lanes
over an artifact that filed one and every arm stayed green.

A18 compares the pair field by field.  A decision file from before the schema
(150001 is the one such dir in the archive) is counted as legacy, not accused.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402


def _pair(tmp_path: Path, run_id: str = "900001", **over) -> Path:
    """A minimal gate dir: the decision record plus the artifact it approves."""
    gate = tmp_path / "benchmarks" / "results" / "gates" / run_id
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    gate.mkdir(parents=True, exist_ok=True)
    decision = {
        "run_id": run_id,
        "base_sha": "882232a" + "0" * 33,
        "branch": f"bench-dev-improved-{run_id}-agent1",
        "approved": {"id": f"{run_id}-thing"},
        "filed": [f"{run_id}-thing"],
        "lane_count": 1,
    }
    artifact = {
        "cycle": run_id,
        "base_sha": decision["base_sha"],
        "branch": decision["branch"],
        "proposals": {
            "approved": f"{run_id}-thing",
            "filed": [f"{run_id}-thing"],
            "record": f"benchmarks/results/gates/{run_id}/proposals_decision.json",
        },
    }
    for key, value in over.items():
        side, _, field = key.partition("__")
        target = decision if side == "decision" else artifact
        if field.startswith("proposals__"):
            target["proposals"][field[len("proposals__"):]] = value
        else:
            target[field] = value
    (gate / "proposals_decision.json").write_text(json.dumps(decision, indent=1))
    if over.get("_no_artifact") is None:
        (gate / "no_gate.json").write_text(json.dumps(artifact, indent=1))
    return tmp_path / "benchmarks"


def _scan(tree: Path):
    rep, counts = [], []
    ce.check_gate_approval(rep, [str(tree)], counts)
    return rep, counts


def test_a_decision_that_matches_its_artifact_is_bound(tmp_path):
    tree = _pair(tmp_path)

    rep, counts = _scan(tree)

    assert [f for f in rep if f["check"].startswith("A18")] == []
    assert counts == [1, 1, 1, 0]


def test_a_decision_built_on_another_base_names_both_commits(tmp_path):
    other = "1" * 40
    tree = _pair(tmp_path, decision__base_sha=other)

    rep, counts = _scan(tree)

    bad = [f for f in rep if f["check"] == "A18-gate-approval-drift"]
    assert len(bad) == 1
    assert other in bad[0]["msg"] and "882232a" in bad[0]["msg"]
    assert counts == [1, 1, 0, 0]


def test_a_decision_naming_a_branch_the_artifact_never_ran_says_so(tmp_path):
    tree = _pair(tmp_path, decision__branch="bench-dev-improved-900001-agent2")

    rep, counts = _scan(tree)

    bad = [f for f in rep if f["check"] == "A18-gate-approval-drift"]
    assert len(bad) == 1
    assert "branch" in bad[0]["msg"]
    assert counts[2] == 0


def test_a_decision_that_approved_a_different_proposal_is_a_drift(tmp_path):
    tree = _pair(tmp_path, decision__approved={"id": "900001-other"})

    rep, _ = _scan(tree)

    bad = [f for f in rep if f["check"] == "A18-gate-approval-drift"]
    assert len(bad) == 1
    assert "approved" in bad[0]["msg"] and "900001-other" in bad[0]["msg"]


def test_lanes_filed_are_compared_as_a_set_not_a_list(tmp_path):
    tree = _pair(tmp_path, decision__filed=["b", "a"],
                 artifact__proposals__filed=["a", "b"])
    # lane_count still says one, so only the count arm may speak.
    rep, counts = _scan(tree)

    bad = [f for f in rep if f["check"] == "A18-gate-approval-drift"]
    assert len(bad) == 1
    assert "lane_count" in bad[0]["msg"]


def test_a_missing_lane_in_the_artifact_is_named(tmp_path):
    tree = _pair(tmp_path, artifact__proposals__filed=["900001-thing", "900001-x"])

    rep, _ = _scan(tree)

    bad = [f for f in rep if f["check"] == "A18-gate-approval-drift"]
    assert len(bad) == 1
    assert "900001-x" in bad[0]["msg"]


def test_a_lane_count_that_does_not_match_its_own_list_is_a_drift(tmp_path):
    tree = _pair(tmp_path, decision__lane_count=8)

    rep, _ = _scan(tree)

    bad = [f for f in rep if f["check"] == "A18-gate-approval-drift"]
    assert len(bad) == 1
    assert "lane_count 8" in bad[0]["msg"]


def test_an_artifact_with_no_filed_list_cannot_bind_and_says_so(tmp_path):
    tree = _pair(tmp_path, artifact__proposals__filed=None)

    rep, _ = _scan(tree)

    bad = [f for f in rep if f["check"] == "A18-gate-approval-drift"]
    assert len(bad) == 1
    assert "lists no proposals.filed" in bad[0]["msg"]


def test_a_record_pointer_that_lost_its_directory_is_a_drift(tmp_path):
    tree = _pair(tmp_path, artifact__proposals__record="proposals_decision.json")

    rep, _ = _scan(tree)

    bad = [f for f in rep if f["check"] == "A18-gate-approval-drift"]
    assert len(bad) == 1
    assert "proposals.record" in bad[0]["msg"]


def test_a_decision_naming_another_run_than_its_directory_is_a_drift(tmp_path):
    tree = _pair(tmp_path, decision__run_id="900002")

    rep, _ = _scan(tree)

    bad = [f for f in rep if f["check"] == "A18-gate-approval-drift"]
    assert len(bad) == 1
    assert "900002" in bad[0]["msg"]


def test_a_legacy_decision_predating_the_schema_is_counted_not_accused(tmp_path):
    tree = _pair(tmp_path, decision__run_id=None)
    # exactly the 150001 shape: no run_id, no filed, no lane_count
    gate = tree / "results" / "gates" / "900001"
    (gate / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": "900001-thing"}}, indent=1))

    rep, counts = _scan(tree)

    assert [f for f in rep if f["check"].startswith("A18")] == []
    assert counts == [1, 0, 0, 1]


def test_a_dir_whose_gate_never_wrote_an_artifact_is_skipped(tmp_path):
    tree = _pair(tmp_path)
    gate = tree / "results" / "gates" / "900001"
    for name in ("no_gate.json", "comparison.json"):
        (gate / name).unlink(missing_ok=True)

    rep, counts = _scan(tree)

    assert [f for f in rep if f["check"].startswith("A18")] == []
    assert counts == [1, 0, 0, 0]


def test_a_comparison_artifact_binds_the_same_way_a_no_gate_one_does(tmp_path):
    tree = _pair(tmp_path)
    gate = tree / "results" / "gates" / "900001"
    (gate / "no_gate.json").rename(gate / "comparison.json")

    rep, counts = _scan(tree)

    assert [f for f in rep if f["check"].startswith("A18")] == []
    assert counts == [1, 1, 1, 0]

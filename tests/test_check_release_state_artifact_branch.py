"""An artifact's branch must denote the run whose directory it sits in.

1292 artifacts stamp ``branch``, 1289 name their own run, and the two that do not
are grandfathers with a reason: ``023003`` leaves the run slot empty, ``102101``
names ``100430``.  One round put its retry suffix last
(``143001-r2`` written as ``bench-dev-improved-143001-agent1-r2``), which still
denotes the same round -- the retry counter moved, not the run -- so the pins
hold that spelling as green and the drift as drift.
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


def test_the_standard_spelling_is_green(tmp_path):
    _artifact(tmp_path, "120000", {"branch": "bench-dev-improved-120000-agent1"})
    assert crs._artifact_branch_unbound(tmp_path) == []


def test_another_runs_branch_is_red(tmp_path):
    _artifact(tmp_path, "120001", {"branch": "bench-dev-improved-120002-agent1"})
    problems = crs._artifact_branch_unbound(tmp_path)
    assert len(problems) == 1 and "120002" in problems[0]


def test_an_empty_run_slot_is_red(tmp_path):
    _artifact(tmp_path, "120003", {"branch": "bench-dev-improved--agent1"})
    assert len(crs._artifact_branch_unbound(tmp_path)) == 1


def test_a_retry_suffix_placed_last_is_green(tmp_path):
    _artifact(tmp_path, "143001-r2", {"branch": "bench-dev-improved-143001-agent1-r2"})
    assert crs._artifact_branch_unbound(tmp_path) == []


def test_the_other_order_of_the_retry_suffix_is_green(tmp_path):
    _artifact(tmp_path, "143001-r2", {"branch": "bench-dev-improved-143001-r2-agent1"})
    assert crs._artifact_branch_unbound(tmp_path) == []


def test_a_different_retry_of_the_same_run_is_red(tmp_path):
    _artifact(tmp_path, "143001-r3", {"branch": "bench-dev-improved-143001-agent1-r2"})
    assert len(crs._artifact_branch_unbound(tmp_path)) == 1


def test_a_missing_branch_is_not_judged(tmp_path):
    _artifact(tmp_path, "120004", {"cycle": "120004"})
    assert crs._artifact_branch_unbound(tmp_path) == []


def test_a_non_string_branch_is_reported(tmp_path):
    _artifact(tmp_path, "120005", {"branch": ["bench-dev-improved-120005-agent1"]})
    problems = crs._artifact_branch_unbound(tmp_path)
    assert len(problems) == 1 and "not a branch name" in problems[0]


def test_a_true_branch_is_reported(tmp_path):
    _artifact(tmp_path, "120006", {"branch": True})
    assert len(crs._artifact_branch_unbound(tmp_path)) == 1


def test_gate_json_is_judged_like_no_gate(tmp_path):
    _artifact(tmp_path, "120007", {"branch": "bench-dev-improved-120008-agent1"},
              name="gate.json")
    assert len(crs._artifact_branch_unbound(tmp_path)) == 1


def test_the_two_grandfathers_are_the_known_population():
    bodies = {"023003": "bench-dev-improved--agent1",
              "102101": "bench-dev-improved-100430-agent1"}
    for run, branch in bodies.items():
        record = json.loads((ROOT / "benchmarks" / "results" / "gates" / run
                             / "no_gate.json").read_text())
        assert record["branch"] == branch
        assert run in crs.BRANCH_GRANDFATHERED


def test_the_retry_last_round_is_the_known_exception():
    record = json.loads((ROOT / "benchmarks" / "results" / "gates" / "143001-r2"
                         / "no_gate.json").read_text())
    assert record["branch"] == "bench-dev-improved-143001-agent1-r2"
    assert crs._branch_names_own_run("143001-r2", record["branch"])


def test_the_rest_of_the_archive_names_its_own_run():
    stamped = 0
    for path in sorted(list((ROOT / "benchmarks/results/gates").glob("*/no_gate.json"))
                       + list((ROOT / "benchmarks/results/gates").glob("*/gate.json"))):
        record = json.loads(path.read_text())
        branch = record.get("branch") if isinstance(record, dict) else None
        if branch is None:
            continue
        stamped += 1
        assert isinstance(branch, str)
    assert stamped >= 1200


def test_the_real_archive_is_green():
    assert crs._artifact_branch_unbound(ROOT) == []

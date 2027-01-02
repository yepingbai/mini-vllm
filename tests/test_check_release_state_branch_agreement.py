"""One round, one branch: its records must not name two lines of work.

``proposals.json``, ``proposals_decision.json`` and the gate artifact each state
the branch the round ran on.  That name is the only handle a later reader has on
the commits.  The identifier arm binds ``cycle`` and ``run_id`` to the directory
name; nothing read ``branch``.

Measured: 691 run directories hold two or more of those records and every one of
them names a single branch.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _dir(root, run):
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _rec(root, run, name, payload):
    ( _dir(root, run) / name).write_text(json.dumps(payload))


def test_two_records_that_name_one_branch_are_green(tmp_path):
    _rec(tmp_path, "210000", "proposals.json", {"branch": "bench-dev-improved-210000-agent1"})
    _rec(tmp_path, "210000", "no_gate.json", {"branch": "bench-dev-improved-210000-agent1"})
    assert crs._record_branch_agreement_unbound(tmp_path) == []


def test_three_records_that_name_one_branch_are_green(tmp_path):
    for name in ("proposals.json", "proposals_decision.json", "no_gate.json"):
        _rec(tmp_path, "210001", name, {"branch": "bench-dev-improved-210001-agent1"})
    assert crs._record_branch_agreement_unbound(tmp_path) == []


def test_two_branches_are_red(tmp_path):
    _rec(tmp_path, "210002", "proposals_decision.json", {"branch": "bench-dev-improved-210002-agent1"})
    _rec(tmp_path, "210002", "no_gate.json", {"branch": "bench-dev-improved-210002-agent1-r2"})
    bad = crs._record_branch_agreement_unbound(tmp_path)
    assert len(bad) == 1 and "210002" in bad[0]


def test_the_text_names_both_records_and_both_branches(tmp_path):
    _rec(tmp_path, "210003", "proposals.json", {"branch": "one"})
    _rec(tmp_path, "210003", "gate.json", {"branch": "two"})
    text = crs._record_branch_agreement_unbound(tmp_path)[0]
    assert "proposals.json" in text and "gate.json" in text
    assert "'one'" in text and "'two'" in text


def test_a_gate_artifact_is_read_too(tmp_path):
    _rec(tmp_path, "210004", "gate.json", {"branch": "a"})
    _rec(tmp_path, "210004", "proposals.json", {"branch": "b"})
    assert len(crs._record_branch_agreement_unbound(tmp_path)) == 1


def test_a_single_record_is_not_judged(tmp_path):
    _rec(tmp_path, "210005", "no_gate.json", {"branch": "anything"})
    assert crs._record_branch_agreement_unbound(tmp_path) == []


def test_a_record_without_a_branch_is_not_judged(tmp_path):
    _rec(tmp_path, "210006", "proposals.json", {"branch": "a"})
    _rec(tmp_path, "210006", "no_gate.json", {"cycle": "210006"})
    assert crs._record_branch_agreement_unbound(tmp_path) == []


def test_an_empty_branch_is_not_judged(tmp_path):
    _rec(tmp_path, "210007", "proposals.json", {"branch": "a"})
    _rec(tmp_path, "210007", "no_gate.json", {"branch": "   "})
    assert crs._record_branch_agreement_unbound(tmp_path) == []


def test_a_branch_that_is_not_a_string_is_not_judged(tmp_path):
    _rec(tmp_path, "210008", "proposals.json", {"branch": "a"})
    _rec(tmp_path, "210008", "no_gate.json", {"branch": 3})
    assert crs._record_branch_agreement_unbound(tmp_path) == []


def test_pytest_json_is_not_judged(tmp_path):
    """Its branch is where the suite finally ran, not the round's branch."""
    _rec(tmp_path, "210009", "proposals.json", {"branch": "bench-dev-improved-210009-agent1"})
    _rec(tmp_path, "210009", "pytest.json", {"branch": "prerelease"})
    assert crs._record_branch_agreement_unbound(tmp_path) == []


def test_pytest_json_does_not_excuse_a_second_record(tmp_path):
    _rec(tmp_path, "210010", "proposals.json", {"branch": "a"})
    _rec(tmp_path, "210010", "gate.json", {"branch": "b"})
    _rec(tmp_path, "210010", "pytest.json", {"branch": "a"})
    assert len(crs._record_branch_agreement_unbound(tmp_path)) == 1


def test_surrounding_space_is_not_a_second_branch(tmp_path):
    _rec(tmp_path, "210011", "proposals.json", {"branch": "a"})
    _rec(tmp_path, "210011", "no_gate.json", {"branch": " a "})
    assert crs._record_branch_agreement_unbound(tmp_path) == []


def test_a_record_that_is_not_a_mapping_is_not_judged(tmp_path):
    _rec(tmp_path, "210012", "proposals.json", {"branch": "a"})
    _dir(tmp_path, "210012").joinpath("no_gate.json").write_text(json.dumps([1]))
    assert crs._record_branch_agreement_unbound(tmp_path) == []


def test_an_unreadable_record_is_not_judged(tmp_path):
    _rec(tmp_path, "210013", "proposals.json", {"branch": "a"})
    _dir(tmp_path, "210013").joinpath("no_gate.json").write_text("{not json")
    assert crs._record_branch_agreement_unbound(tmp_path) == []


def test_an_empty_tree_is_green(tmp_path):
    assert crs._record_branch_agreement_unbound(tmp_path) == []

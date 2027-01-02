"""A decision approves a proposal the aggregate beside it files."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_approved_proposal_is_one_the_aggregate_filed_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _root(tmp_path: Path) -> Path:
    (tmp_path / "benchmarks" / "results" / "gates").mkdir(parents=True)
    return tmp_path


def _file(root: Path, run: str, name: str, payload) -> None:
    where = root / "benchmarks" / "results" / "gates" / run
    where.mkdir(parents=True, exist_ok=True)
    text = payload if isinstance(payload, str) else json.dumps(payload)
    (where / name).write_text(text, encoding="utf-8")


def _pair(root: Path, run: str, aggregate, approved) -> None:
    _file(root, run, "proposals.json", aggregate)
    _file(root, run, "proposals_decision.json", {"approved": {"id": approved}})


def test_an_approval_the_aggregate_files_is_not_reported(checked, tmp_path):
    root = _root(tmp_path)
    _pair(root, "120000", {"proposals": [{"id": "120000-p1"}]}, "120000-p1")
    assert checked._approved_proposal_is_one_the_aggregate_filed_unbound(root) == []


def test_an_approval_the_aggregate_never_files_is_reported(checked, tmp_path):
    root = _root(tmp_path)
    _pair(root, "120000", {"proposals": [{"id": "120000-p2"}]}, "120000-p1")
    findings = checked._approved_proposal_is_one_the_aggregate_filed_unbound(root)
    assert len(findings) == 1
    assert "120000-p1" in findings[0]


def test_every_list_the_aggregate_has_used_is_read(checked, tmp_path):
    root = _root(tmp_path)
    for key in ("proposals", "lanes", "filed", "proposed", "filed_lanes", "admitted"):
        _pair(root, "12000" + key[:1], {key: [{"id": "12000" + key[:1] + "-p1"}]},
              "12000" + key[:1] + "-p1")
    assert checked._approved_proposal_is_one_the_aggregate_filed_unbound(root) == []


def test_a_plain_string_in_a_list_counts_as_filed(checked, tmp_path):
    root = _root(tmp_path)
    _pair(root, "120000", {"filed": ["120000-p1"]}, "120000-p1")
    assert checked._approved_proposal_is_one_the_aggregate_filed_unbound(root) == []


def test_a_top_level_list_counts_as_the_filed_set(checked, tmp_path):
    root = _root(tmp_path)
    _pair(root, "120000", [{"id": "120000-p1"}], "120000-p1")
    assert checked._approved_proposal_is_one_the_aggregate_filed_unbound(root) == []


def test_a_bare_approved_string_is_read(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "120000", "proposals.json", {"filed": ["120000-p1"]})
    _file(root, "120000", "proposals_decision.json", {"approved": "120000-p1"})
    assert checked._approved_proposal_is_one_the_aggregate_filed_unbound(root) == []


def test_a_decision_with_no_approval_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "120000", "proposals.json", {"filed": ["120000-p1"]})
    _file(root, "120000", "proposals_decision.json", {"approved": None})
    assert checked._approved_proposal_is_one_the_aggregate_filed_unbound(root) == []


def test_a_blank_approval_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _pair(root, "120000", {"filed": ["120000-p1"]}, "  ")
    assert checked._approved_proposal_is_one_the_aggregate_filed_unbound(root) == []


def test_an_aggregate_with_no_ids_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _pair(root, "120000", {"cycle": "120000"}, "120000-p1")
    assert checked._approved_proposal_is_one_the_aggregate_filed_unbound(root) == []


def test_a_decision_without_an_aggregate_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "120000", "proposals_decision.json", {"approved": {"id": "120000-p1"}})
    assert checked._approved_proposal_is_one_the_aggregate_filed_unbound(root) == []


def test_an_unreadable_decision_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _pair(root, "120000", {"filed": ["120000-p1"]}, "120000-p1")
    _file(root, "120000", "proposals_decision.json", "{not json")
    assert checked._approved_proposal_is_one_the_aggregate_filed_unbound(root) == []


def test_an_unreadable_aggregate_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _file(root, "120000", "proposals.json", "{not json")
    _file(root, "120000", "proposals_decision.json", {"approved": {"id": "120000-p1"}})
    assert checked._approved_proposal_is_one_the_aggregate_filed_unbound(root) == []


def test_a_missing_gates_directory_is_not_reported(checked, tmp_path):
    assert checked._approved_proposal_is_one_the_aggregate_filed_unbound(tmp_path) == []

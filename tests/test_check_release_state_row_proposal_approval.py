"""A ledger row names the proposal the round approved."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_row_names_the_proposal_the_round_approved_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _root(tmp_path: Path) -> Path:
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    (tmp_path / "benchmarks" / "results" / "gates").mkdir(parents=True)
    return tmp_path


def _row(root: Path, run: str, payload) -> None:
    text = payload if isinstance(payload, str) else json.dumps(payload)
    (root / "benchmarks" / "ledger" / f"{run}.json").write_text(text, encoding="utf-8")


def _decision(root: Path, run: str, payload) -> None:
    where = root / "benchmarks" / "results" / "gates" / run
    where.mkdir(parents=True, exist_ok=True)
    text = payload if isinstance(payload, str) else json.dumps(payload)
    (where / "proposals_decision.json").write_text(text, encoding="utf-8")


def test_a_row_naming_the_approval_is_not_reported(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "120000", {"proposal_id": "120000-p1"})
    _decision(root, "120000", {"approved": {"id": "120000-p1"}})
    assert checked._row_names_the_proposal_the_round_approved_unbound(root) == []


def test_a_row_naming_another_proposal_is_reported(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "120000", {"proposal_id": "120000-p2"})
    _decision(root, "120000", {"approved": {"id": "120000-p1"}})
    findings = checked._row_names_the_proposal_the_round_approved_unbound(root)
    assert len(findings) == 1
    assert "120000-p2" in findings[0] and "120000-p1" in findings[0]


def test_the_decision_longer_spelling_of_the_same_name_binds(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "151003", {"proposal_id": "profile-attribution"})
    _decision(root, "151003", {"approved": {"id": "151003-profile-attribution"}})
    assert checked._row_names_the_proposal_the_round_approved_unbound(root) == []


def test_a_bare_approved_string_is_read(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "120000", {"proposal_id": "120000-p1"})
    _decision(root, "120000", {"approved": "120000-p1"})
    assert checked._row_names_the_proposal_the_round_approved_unbound(root) == []


def test_the_none_sentinel_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "120000", {"proposal_id": "none"})
    _decision(root, "120000", {"approved": {"id": "120000-p1"}})
    assert checked._row_names_the_proposal_the_round_approved_unbound(root) == []


def test_a_blank_id_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "120000", {"proposal_id": "  "})
    _decision(root, "120000", {"approved": {"id": "120000-p1"}})
    assert checked._row_names_the_proposal_the_round_approved_unbound(root) == []


def test_a_non_string_id_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "120000", {"proposal_id": None})
    _decision(root, "120000", {"approved": {"id": "120000-p1"}})
    assert checked._row_names_the_proposal_the_round_approved_unbound(root) == []


def test_a_row_without_a_decision_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "120000", {"proposal_id": "120000-p1"})
    assert checked._row_names_the_proposal_the_round_approved_unbound(root) == []


def test_a_decision_without_an_approval_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "120000", {"proposal_id": "120000-p1"})
    _decision(root, "120000", {"approved": None})
    assert checked._row_names_the_proposal_the_round_approved_unbound(root) == []


def test_an_unreadable_row_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "120000", "{not json")
    _decision(root, "120000", {"approved": {"id": "120000-p1"}})
    assert checked._row_names_the_proposal_the_round_approved_unbound(root) == []


def test_an_unreadable_decision_is_not_judged(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "120000", {"proposal_id": "120000-p1"})
    _decision(root, "120000", "{not json")
    assert checked._row_names_the_proposal_the_round_approved_unbound(root) == []


def test_a_tree_without_ledger_or_gates_is_not_reported(checked, tmp_path):
    assert checked._row_names_the_proposal_the_round_approved_unbound(tmp_path) == []


def test_the_suffix_rule_does_not_bind_an_unrelated_name(checked, tmp_path):
    root = _root(tmp_path)
    _row(root, "120000", {"proposal_id": "p1"})
    _decision(root, "120000", {"approved": {"id": "120000-other"}})
    findings = checked._row_names_the_proposal_the_round_approved_unbound(root)
    assert len(findings) == 1

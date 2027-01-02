"""Tests for the arm that holds a rejection to a proposal its round filed."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_rejection_names_a_proposal_the_round_filed_unbound"


def _module():
    spec = importlib.util.spec_from_file_location(
        "release_state_under_test", ROOT / "scripts" / "check_release_state.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def arm():
    return getattr(_module(), ARM)


def _gate(tmp_path: Path, name: str = "120000",
          proposals: object = None, decision: object = None) -> Path:
    directory = tmp_path / "benchmarks" / "results" / "gates" / name
    directory.mkdir(parents=True, exist_ok=True)
    if proposals is not False:
        body = proposals if proposals is not None else {
            "proposals": [{"id": "120000-p1"}, {"id": "120000-p2"}]
        }
        (directory / "proposals.json").write_text(json.dumps(body), encoding="utf-8")
    if decision is not False:
        body = decision if decision is not None else {
            "filed": ["120000-p1", "120000-p2"],
            "approved": {"id": "120000-p1"},
            "rejected": [{"id": "120000-p2", "reason": "one variable per round"}],
        }
        (directory / "proposals_decision.json").write_text(json.dumps(body),
                                                           encoding="utf-8")
    return tmp_path


def test_a_rejection_of_a_filed_proposal_is_silent(arm, tmp_path):
    assert arm(_gate(tmp_path)) == []


def test_a_rejection_naming_an_unfiled_proposal_breaks(arm, tmp_path):
    decision = {"rejected": [{"id": "120000-p9", "reason": "x"}]}
    assert len(arm(_gate(tmp_path, decision=decision))) == 1


def test_the_break_names_the_directory(arm, tmp_path):
    decision = {"rejected": [{"id": "120000-p9"}]}
    message = arm(_gate(tmp_path, decision=decision))[0]
    assert "gates/120000" in message


def test_the_break_names_the_rejected_id(arm, tmp_path):
    decision = {"rejected": [{"id": "120000-p9"}]}
    assert "120000-p9" in arm(_gate(tmp_path, decision=decision))[0]


def test_an_empty_rejection_list_is_silent(arm, tmp_path):
    assert arm(_gate(tmp_path, decision={"rejected": []})) == []


def test_a_directory_without_proposals_is_skipped(arm, tmp_path):
    assert arm(_gate(tmp_path, proposals=False)) == []


def test_a_directory_without_a_decision_is_skipped(arm, tmp_path):
    assert arm(_gate(tmp_path, decision=False)) == []


def test_a_proposals_half_that_is_a_list_is_skipped(arm, tmp_path):
    assert arm(_gate(tmp_path, proposals=[{"id": "120000-p1"}])) == []


def test_a_decision_half_that_is_a_list_is_skipped(arm, tmp_path):
    assert arm(_gate(tmp_path, decision=[{"id": "120000-p2"}])) == []


def test_a_proposal_list_of_the_wrong_shape_is_skipped(arm, tmp_path):
    assert arm(_gate(tmp_path, proposals={"proposals": "120000-p1"})) == []


def test_a_rejection_list_of_the_wrong_shape_is_skipped(arm, tmp_path):
    assert arm(_gate(tmp_path, decision={"rejected": "120000-p2"})) == []


def test_a_proposals_file_without_string_ids_is_skipped(arm, tmp_path):
    proposals = {"proposals": [{"id": 7}]}
    decision = {"rejected": [{"id": "120000-p9"}]}
    assert arm(_gate(tmp_path, proposals=proposals, decision=decision)) == []


def test_a_rejection_entry_without_an_id_is_skipped(arm, tmp_path):
    assert arm(_gate(tmp_path, decision={"rejected": [{"reason": "x"}]})) == []


def test_a_rejection_entry_that_is_a_string_is_skipped(arm, tmp_path):
    assert arm(_gate(tmp_path, decision={"rejected": ["120000-p9"]})) == []


def test_a_malformed_half_is_skipped(arm, tmp_path):
    root = _gate(tmp_path)
    path = root / "benchmarks" / "results" / "gates" / "120000" / "proposals.json"
    path.write_text("{not json", encoding="utf-8")
    assert arm(root) == []


def test_the_filed_list_is_not_the_reference(arm, tmp_path):
    proposals = {"proposals": [{"id": "120000-p1"}]}
    decision = {"filed": ["120000-p2"], "rejected": [{"id": "120000-p1"}]}
    assert arm(_gate(tmp_path, proposals=proposals, decision=decision)) == []


def test_the_archive_agrees_with_itself_and_the_arm_is_wired(arm):
    assert arm(ROOT) == []
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "    bad_rejection_names_a_proposal_the_round_filed = "
        "_rejection_names_a_proposal_the_round_filed_unbound(root)\n"
    ) in source
    assert "a decision rejects a proposal its round never filed: " in source

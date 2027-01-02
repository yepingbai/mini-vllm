"""A filed proposal must not declare that its lane changed code."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_proposal_declares_the_lane_is_read_only_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _aggregate(root: Path, run: str, proposals) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run, "proposals": proposals}
    text = proposals if isinstance(proposals, str) else json.dumps(body)
    (gate / "proposals.json").write_text(text, encoding="utf-8")
    return root


def test_a_read_only_proposal_is_green(checked, tmp_path):
    _aggregate(tmp_path, "130000", [{"id": "130000-p1", "read_only": True}])
    assert checked._proposal_declares_the_lane_is_read_only_unbound(tmp_path) == []


def test_a_proposal_that_says_it_changed_code_is_reported(checked, tmp_path):
    _aggregate(tmp_path, "130000", [{"id": "130000-p1", "read_only": False}])
    findings = checked._proposal_declares_the_lane_is_read_only_unbound(tmp_path)
    assert len(findings) == 1
    assert "130000" in findings[0] and "130000-p1" in findings[0]


def test_a_string_flag_is_reported(checked, tmp_path):
    _aggregate(tmp_path, "130000", [{"id": "130000-p1", "read_only": "yes"}])
    assert len(checked._proposal_declares_the_lane_is_read_only_unbound(tmp_path)) == 1


def test_a_proposal_without_the_flag_is_not_judged(checked, tmp_path):
    _aggregate(tmp_path, "130000", [{"id": "130000-p1", "lane": "evidence"}])
    assert checked._proposal_declares_the_lane_is_read_only_unbound(tmp_path) == []


def test_an_unnamed_offending_proposal_is_still_reported(checked, tmp_path):
    _aggregate(tmp_path, "130000", [{"read_only": False}])
    findings = checked._proposal_declares_the_lane_is_read_only_unbound(tmp_path)
    assert len(findings) == 1 and "<unnamed>" in findings[0]


def test_every_offending_proposal_is_reported(checked, tmp_path):
    _aggregate(
        tmp_path,
        "130000",
        [{"id": "130000-p1", "read_only": False}, {"id": "130000-p2", "read_only": False}],
    )
    assert len(checked._proposal_declares_the_lane_is_read_only_unbound(tmp_path)) == 2


def test_an_entry_that_is_not_an_object_is_not_judged(checked, tmp_path):
    _aggregate(tmp_path, "130000", [{"id": "130000-p1", "read_only": True}, 7, "x"])
    assert checked._proposal_declares_the_lane_is_read_only_unbound(tmp_path) == []


def test_a_null_flag_is_reported(checked, tmp_path):
    _aggregate(tmp_path, "130000", [{"id": "130000-p1", "read_only": None}])
    assert len(checked._proposal_declares_the_lane_is_read_only_unbound(tmp_path)) == 1


def test_a_file_without_a_proposals_list_is_not_judged(checked, tmp_path):
    _aggregate(tmp_path, "130000", {"id": "not-a-list"})
    assert checked._proposal_declares_the_lane_is_read_only_unbound(tmp_path) == []


def test_a_file_that_will_not_parse_is_not_judged(checked, tmp_path):
    _aggregate(tmp_path, "130000", "{not json")
    assert checked._proposal_declares_the_lane_is_read_only_unbound(tmp_path) == []


def test_two_rounds_are_judged_on_their_own(checked, tmp_path):
    _aggregate(tmp_path, "130000", [{"id": "130000-p1", "read_only": True}])
    _aggregate(tmp_path, "140000", [{"id": "140000-p1", "read_only": False}])
    findings = checked._proposal_declares_the_lane_is_read_only_unbound(tmp_path)
    assert len(findings) == 1 and "140000" in findings[0]


def test_a_root_without_gates_is_green(checked, tmp_path):
    assert checked._proposal_declares_the_lane_is_read_only_unbound(tmp_path) == []


def test_the_real_archive_still_passes(checked):
    assert checked._proposal_declares_the_lane_is_read_only_unbound(ROOT) == []

"""A round's decision must be dated after the proposals it rules on."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARM = "_decision_is_taken_after_the_proposals_were_filed_unbound"


@pytest.fixture(scope="module")
def checked():
    spec = importlib.util.spec_from_file_location(
        "check_release_state", ROOT / "scripts" / "check_release_state.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_release_state"] = module
    spec.loader.exec_module(module)
    return module


def _round(root: Path, run: str, filed_at, decided_at) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(
        json.dumps({"filed_at": filed_at}), encoding="utf-8"
    )
    (gate / "proposals_decision.json").write_text(
        json.dumps({"decided_at": decided_at}), encoding="utf-8"
    )
    return root


def test_a_later_decision_is_green(checked, tmp_path):
    _round(tmp_path, "191016", "2026-12-24T19:10:16+08:00", "2026-12-24T19:11:00+08:00")
    assert checked._decision_is_taken_after_the_proposals_were_filed_unbound(tmp_path) == []


def test_a_same_second_decision_is_green(checked, tmp_path):
    _round(tmp_path, "191016", "2026-12-24T19:10:16+08:00", "2026-12-24T19:10:16+08:00")
    assert checked._decision_is_taken_after_the_proposals_were_filed_unbound(tmp_path) == []


def test_an_earlier_decision_is_reported(checked, tmp_path):
    _round(tmp_path, "191016", "2026-12-24T19:10:16+08:00", "2026-12-24T19:08:16+08:00")
    findings = checked._decision_is_taken_after_the_proposals_were_filed_unbound(tmp_path)
    assert len(findings) == 1
    assert "191016" in findings[0]


def test_a_grandfathered_round_is_not_judged(checked, tmp_path):
    _round(tmp_path, "102419", "2026-12-22T10:21:45+08:00", "2026-12-22T10:19:45+08:00")
    assert checked._decision_is_taken_after_the_proposals_were_filed_unbound(tmp_path) == []


def test_a_round_without_a_proposal_file_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "191016"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps({"decided_at": "2026-12-24T19:08:16+08:00"}), encoding="utf-8"
    )
    assert checked._decision_is_taken_after_the_proposals_were_filed_unbound(tmp_path) == []


def test_an_absent_filing_stamp_is_not_judged(checked, tmp_path):
    _round(tmp_path, "191016", None, "2026-12-24T19:08:16+08:00")
    assert checked._decision_is_taken_after_the_proposals_were_filed_unbound(tmp_path) == []


def test_an_absent_decision_stamp_is_not_judged(checked, tmp_path):
    _round(tmp_path, "191016", "2026-12-24T19:10:16+08:00", None)
    assert checked._decision_is_taken_after_the_proposals_were_filed_unbound(tmp_path) == []


def test_an_unparseable_stamp_is_not_judged(checked, tmp_path):
    _round(tmp_path, "191016", "yesterday", "2026-12-24T19:08:16+08:00")
    assert checked._decision_is_taken_after_the_proposals_were_filed_unbound(tmp_path) == []


def test_a_naive_and_an_aware_stamp_are_not_judged(checked, tmp_path):
    _round(tmp_path, "191016", "2026-12-24T19:10:16+08:00", "2026-12-24T19:08:16")
    assert checked._decision_is_taken_after_the_proposals_were_filed_unbound(tmp_path) == []


def test_two_rounds_are_judged_on_their_own(checked, tmp_path):
    _round(tmp_path, "191016", "2026-12-24T19:10:16+08:00", "2026-12-24T19:11:00+08:00")
    _round(tmp_path, "192000", "2026-12-24T19:10:16+08:00", "2026-12-24T19:09:00+08:00")
    findings = checked._decision_is_taken_after_the_proposals_were_filed_unbound(tmp_path)
    assert len(findings) == 1 and "192000" in findings[0]


def test_a_record_that_will_not_parse_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "191016"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text("{not json", encoding="utf-8")
    (gate / "proposals_decision.json").write_text(
        json.dumps({"decided_at": "2026-12-24T19:08:16+08:00"}), encoding="utf-8"
    )
    assert checked._decision_is_taken_after_the_proposals_were_filed_unbound(tmp_path) == []


def test_a_shapeless_record_is_not_judged(checked, tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "191016"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(
        json.dumps([{"filed_at": "2026-12-24T19:10:16+08:00"}]), encoding="utf-8"
    )
    (gate / "proposals_decision.json").write_text(
        json.dumps({"decided_at": "2026-12-24T19:08:16+08:00"}), encoding="utf-8"
    )
    assert checked._decision_is_taken_after_the_proposals_were_filed_unbound(tmp_path) == []


def test_the_real_archive_still_passes(checked):
    assert checked._decision_is_taken_after_the_proposals_were_filed_unbound(ROOT) == []

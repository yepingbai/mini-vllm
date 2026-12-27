"""A lane that binds itself to a proposal binds to one its round filed."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_lane_binds_to_a_proposal_its_round_filed_unbound as arm,
)


def build(
    tmp_path: Path,
    lane: dict[str, object] | None = None,
    round_docs: dict[str, object] | None = None,
    run_id: str = "020430",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if lane is None:
        lane = {"proposal_id": f"{run_id}-p4"}
    if round_docs is None:
        round_docs = {"proposals.json": {"proposals": [{"id": f"{run_id}-p4"}]}}
    (base / "lane_p1.json").write_text(json.dumps(lane), encoding="utf-8")
    for name, doc in round_docs.items():
        (base / name).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_binding_the_round_filed_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_no_binding_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"note": "read-only probe"})
    assert arm(tmp_path) == []


def test_a_blank_binding_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"proposal_id": "   "})
    assert arm(tmp_path) == []


def test_a_non_text_binding_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"proposal_id": 20430})
    assert arm(tmp_path) == []


def test_a_round_that_files_no_ids_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, round_docs={"proposals.json": {"proposals": []}})
    assert arm(tmp_path) == []


def test_a_binding_the_round_never_filed_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"proposal_id": "012432-p4"})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert "012432-p4" in report[0]


def test_the_filed_list_can_name_the_proposal(tmp_path: Path) -> None:
    build(
        tmp_path,
        round_docs={"proposals_decision.json": {"filed": ["020430-p1", "020430-p4"]}},
    )
    assert arm(tmp_path) == []


def test_the_decision_can_name_the_proposal(tmp_path: Path) -> None:
    build(
        tmp_path,
        round_docs={"proposals_decision.json": {"approved": {"id": "020430-p4"}}},
    )
    assert arm(tmp_path) == []


def test_the_rejected_list_can_name_the_proposal(tmp_path: Path) -> None:
    build(
        tmp_path,
        round_docs={"proposals_decision.json": {"rejected": [{"id": "020430-p4"}]}},
    )
    assert arm(tmp_path) == []


def test_a_bare_string_proposal_entry_counts(tmp_path: Path) -> None:
    build(tmp_path, round_docs={"proposals.json": {"proposals": ["020430-p4"]}})
    assert arm(tmp_path) == []


def test_a_padded_binding_still_matches(tmp_path: Path) -> None:
    build(tmp_path, lane={"proposal_id": " 020430-p4 "})
    assert arm(tmp_path) == []


def test_every_filing_of_a_round_is_read(tmp_path: Path) -> None:
    base = build(tmp_path)
    gates = base / "benchmarks" / "results" / "gates" / "020430"
    (gates / "lane_p2.json").write_text(json.dumps({"proposal_id": "000747-p4"}), encoding="utf-8")
    (gates / "lane_p3.json").write_text(
        json.dumps({"proposal_id": "020430-p4"}), encoding="utf-8"
    )
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p2.json" in report[0]


def test_the_report_names_what_the_round_did_file(tmp_path: Path) -> None:
    build(
        tmp_path,
        lane={"proposal_id": "000747-p4"},
        round_docs={"proposals.json": {"proposals": [{"id": "020430-p1"}]}},
    )
    report = arm(tmp_path)
    assert len(report) == 1
    assert "020430-p1" in report[0]


def test_a_file_that_is_not_json_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_tree_without_gate_directories_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []

"""A lane that names a branch names the branch its round filed on."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_lane_names_the_branch_the_round_filed_on_unbound as arm,
)

BRANCH = "bench-dev-improved-004459-agent1"


def build(
    tmp_path: Path,
    lane: dict[str, object] | None = None,
    round_doc: dict[str, object] | None = None,
    run_id: str = "004459",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if lane is None:
        lane = {"branch": BRANCH}
    if round_doc is None:
        round_doc = {"branch": BRANCH}
    (base / "lane_p1.json").write_text(json.dumps(lane), encoding="utf-8")
    if round_doc:
        (base / "proposals.json").write_text(json.dumps(round_doc), encoding="utf-8")
    return tmp_path


def test_a_filing_that_matches_its_round_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_no_branch_on_the_filing_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"note": "read-only probe"})
    assert arm(tmp_path) == []


def test_a_blank_branch_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"branch": "   "})
    assert arm(tmp_path) == []


def test_a_non_text_branch_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"branch": 4459})
    assert arm(tmp_path) == []


def test_a_round_that_states_no_branch_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, round_doc={"cycle": "004459"})
    assert arm(tmp_path) == []


def test_no_sibling_record_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, round_doc={})
    assert arm(tmp_path) == []


def test_a_filing_from_another_line_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"branch": "bench-dev-improved-000747-agent1"})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert "000747" in report[0]
    assert BRANCH in report[0]


def test_a_padded_filing_branch_still_matches(tmp_path: Path) -> None:
    build(tmp_path, lane={"branch": f" {BRANCH} "})
    assert arm(tmp_path) == []


def test_a_padded_round_branch_still_matches(tmp_path: Path) -> None:
    build(tmp_path, round_doc={"branch": f" {BRANCH}\n"})
    assert arm(tmp_path) == []


def test_the_decision_beside_it_can_state_the_branch(tmp_path: Path) -> None:
    base = build(tmp_path, round_doc={})
    (base / "benchmarks" / "results" / "gates" / "004459" / "proposals_decision.json").write_text(
        json.dumps({"branch": BRANCH}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_the_artifact_beside_it_can_state_the_branch(tmp_path: Path) -> None:
    base = build(tmp_path, round_doc={})
    (base / "benchmarks" / "results" / "gates" / "004459" / "no_gate.json").write_text(
        json.dumps({"branch": BRANCH}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_the_gate_artifact_beside_it_can_state_the_branch(tmp_path: Path) -> None:
    base = build(tmp_path, round_doc={})
    (base / "benchmarks" / "results" / "gates" / "004459" / "gate.json").write_text(
        json.dumps({"branch": BRANCH}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_every_filing_of_a_round_is_read(tmp_path: Path) -> None:
    base = build(tmp_path)
    gates = base / "benchmarks" / "results" / "gates" / "004459"
    (gates / "lane_p2.json").write_text(json.dumps({"branch": "other-line"}), encoding="utf-8")
    (gates / "lane_p3.json").write_text(json.dumps({"branch": BRANCH}), encoding="utf-8")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p2.json" in report[0]


def test_a_file_that_is_not_json_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_tree_without_gate_directories_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []

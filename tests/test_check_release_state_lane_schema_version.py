"""A lane's schema_version has to be one its own round stamps."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_lane_stamps_the_schema_version_its_round_states_unbound as arm,
)


def build(
    tmp_path: Path,
    lane: dict[str, object] | None = None,
    round_docs: dict[str, object] | None = None,
    run_id: str = "034144",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if lane is None:
        lane = {"schema_version": 1}
    if round_docs is None:
        round_docs = {"no_gate.json": {"schema_version": 1}}
    (base / "lane_p1.json").write_text(json.dumps(lane), encoding="utf-8")
    for name, doc in round_docs.items():
        (base / name).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_version_the_round_stamps_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_no_version_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"note": "read-only probe"})
    assert arm(tmp_path) == []


def test_a_round_that_stamps_no_version_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, round_docs={"no_gate.json": {"cycle": "034144"}})
    assert arm(tmp_path) == []


def test_a_version_the_round_never_wrote_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"schema_version": 2})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert "2" in report[0]


def test_a_version_written_as_text_is_not_the_number(tmp_path: Path) -> None:
    build(tmp_path, lane={"schema_version": "1"})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "'1'" in report[0]


def test_a_boolean_is_not_the_number_one(tmp_path: Path) -> None:
    build(tmp_path, lane={"schema_version": True})
    assert len(arm(tmp_path)) == 1


def test_the_decision_can_stamp_the_version(tmp_path: Path) -> None:
    build(tmp_path, round_docs={"proposals_decision.json": {"schema_version": 1}})
    assert arm(tmp_path) == []


def test_the_manifest_can_stamp_the_version(tmp_path: Path) -> None:
    build(tmp_path, round_docs={"proposals.json": {"schema_version": 1}})
    assert arm(tmp_path) == []


def test_a_gate_round_can_stamp_the_version(tmp_path: Path) -> None:
    build(tmp_path, round_docs={"gate.json": {"schema_version": 1}})
    assert arm(tmp_path) == []


def test_any_document_of_the_round_can_stamp_it(tmp_path: Path) -> None:
    build(
        tmp_path,
        lane={"schema_version": 1},
        round_docs={"no_gate.json": {"schema_version": 2}, "gate.json": {"schema_version": 1}},
    )
    assert arm(tmp_path) == []


def test_every_filing_of_a_round_is_read(tmp_path: Path) -> None:
    base = build(tmp_path)
    gates = base / "benchmarks" / "results" / "gates" / "034144"
    (gates / "lane_p2.json").write_text(json.dumps({"schema_version": 3}), encoding="utf-8")
    (gates / "lane_p3.json").write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p2.json" in report[0]


def test_a_file_that_is_not_json_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_tree_without_gate_directories_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_round_document_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, round_docs={"no_gate.json": ["034144"]})
    assert arm(tmp_path) == []


def test_a_nested_version_value_is_compared_as_written(tmp_path: Path) -> None:
    build(tmp_path, lane={"schema_version": {"major": 1}})
    assert len(arm(tmp_path)) == 1

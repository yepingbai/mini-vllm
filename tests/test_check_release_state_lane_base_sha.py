"""A lane's base_sha has to be the base its own round states."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_lane_files_against_the_base_its_round_states_unbound as arm,
)

MINE = "a" * 40
THEIRS = "b" * 40


def build(
    tmp_path: Path,
    lane: dict[str, object] | None = None,
    round_docs: dict[str, object] | None = None,
    run_id: str = "030149",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if lane is None:
        lane = {"base_sha": MINE}
    if round_docs is None:
        round_docs = {"no_gate.json": {"base_sha": MINE}}
    (base / "lane_p1.json").write_text(json.dumps(lane), encoding="utf-8")
    for name, doc in round_docs.items():
        (base / name).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_base_the_round_states_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_no_base_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"note": "read-only probe"})
    assert arm(tmp_path) == []


def test_a_blank_base_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"base_sha": "   "})
    assert arm(tmp_path) == []


def test_a_non_text_base_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"base_sha": 30149})
    assert arm(tmp_path) == []


def test_a_round_that_states_no_base_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, round_docs={"no_gate.json": {"cycle": "030149"}})
    assert arm(tmp_path) == []


def test_a_base_the_round_never_stated_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"base_sha": THEIRS})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert THEIRS in report[0]
    assert MINE in report[0]


def test_the_decision_can_state_the_base(tmp_path: Path) -> None:
    build(tmp_path, round_docs={"proposals_decision.json": {"base_sha": MINE}})
    assert arm(tmp_path) == []


def test_the_manifest_can_state_the_base(tmp_path: Path) -> None:
    build(tmp_path, round_docs={"proposals.json": {"base_sha": MINE}})
    assert arm(tmp_path) == []


def test_a_gate_round_can_state_the_base(tmp_path: Path) -> None:
    build(tmp_path, round_docs={"gate.json": {"base_sha": MINE}})
    assert arm(tmp_path) == []


def test_a_padded_base_still_matches(tmp_path: Path) -> None:
    build(tmp_path, lane={"base_sha": f" {MINE} "})
    assert arm(tmp_path) == []


def test_the_first_document_that_states_a_base_is_the_one_read(tmp_path: Path) -> None:
    build(
        tmp_path,
        lane={"base_sha": THEIRS},
        round_docs={"no_gate.json": {"base_sha": MINE}, "gate.json": {"base_sha": THEIRS}},
    )
    report = arm(tmp_path)
    assert len(report) == 1

    build(
        tmp_path / "second",
        lane={"base_sha": MINE},
        round_docs={"no_gate.json": {"base_sha": MINE}, "gate.json": {"base_sha": THEIRS}},
    )
    assert arm(tmp_path / "second") == []


def test_every_filing_of_a_round_is_read(tmp_path: Path) -> None:
    base = build(tmp_path)
    gates = base / "benchmarks" / "results" / "gates" / "030149"
    (gates / "lane_p2.json").write_text(json.dumps({"base_sha": THEIRS}), encoding="utf-8")
    (gates / "lane_p3.json").write_text(json.dumps({"base_sha": MINE}), encoding="utf-8")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p2.json" in report[0]


def test_a_file_that_is_not_json_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_tree_without_gate_directories_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_round_folder_whose_document_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, round_docs={"no_gate.json": ["030149"]})
    assert arm(tmp_path) == []

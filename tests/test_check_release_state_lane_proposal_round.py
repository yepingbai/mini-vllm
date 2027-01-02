"""The proposal a lane carries has to name the round that holds it."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_lane_s_proposal_names_the_round_that_holds_it_unbound as arm,
)


def build(
    tmp_path: Path,
    lane: dict[str, object] | None = None,
    run_id: str = "042409",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "lane_p1.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if lane is None:
        lane = {"proposal": f"{run_id}-p4"}
    (base / "lane_p1.json").write_text(json.dumps(lane), encoding="utf-8")
    return tmp_path


def test_a_bare_id_of_this_round_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_record_of_this_round_is_clean(tmp_path: Path) -> None:
    build(tmp_path, lane={"proposal": {"id": "042409-l2", "lane": "padded-pane"}})
    assert arm(tmp_path) == []


def test_no_proposal_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"note": "read-only probe"})
    assert arm(tmp_path) == []


def test_an_explicit_null_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"proposal": None})
    assert arm(tmp_path) == []


def test_a_blank_id_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"proposal": "   "})
    assert arm(tmp_path) == []


def test_a_record_without_an_id_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"proposal": {"lane": "padded-pane"}})
    assert arm(tmp_path) == []


def test_a_non_text_id_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, lane={"proposal": {"id": 42409}})
    assert arm(tmp_path) == []


def test_another_round_s_id_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"proposal": "023039-r6-batch12-certificate"})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p1.json" in report[0]
    assert "023039-r6-batch12-certificate" in report[0]


def test_another_round_s_record_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"proposal": {"id": "055236-l1"}})
    assert len(arm(tmp_path)) == 1


def test_an_id_that_merely_starts_with_the_round_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, lane={"proposal": {"id": "0424090-p1"}})
    assert len(arm(tmp_path)) == 1


def test_the_bare_round_id_names_it(tmp_path: Path) -> None:
    build(tmp_path, lane={"proposal": "042409"})
    assert arm(tmp_path) == []


def test_a_padded_id_still_names_the_round(tmp_path: Path) -> None:
    build(tmp_path, lane={"proposal": " 042409-p1 "})
    assert arm(tmp_path) == []


def test_every_filing_of_a_round_is_read(tmp_path: Path) -> None:
    base = build(tmp_path)
    gates = base / "benchmarks" / "results" / "gates" / "042409"
    (gates / "lane_p2.json").write_text(json.dumps({"proposal": "000747-p4"}), encoding="utf-8")
    (gates / "lane_p3.json").write_text(json.dumps({"proposal": "042409-p2"}), encoding="utf-8")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "lane_p2.json" in report[0]


def test_a_file_that_is_not_json_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_tree_without_gate_directories_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []

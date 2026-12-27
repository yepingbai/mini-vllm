"""A filed proposal names the lane that filed it."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_filed_proposal_names_the_lane_that_filed_it_unbound as arm,
)


def proposal(lane: object = "probe", pid: object = "143713-p1") -> dict[str, object]:
    row: dict[str, object] = {"title": "a rule", "detail": "本轮实测 2012 份 0 破"}
    if lane is not None:
        row["lane"] = lane
    if pid is not None:
        row["id"] = pid
    return row


def build(
    tmp_path: Path,
    items: object = None,
    run_id: str = "143713",
    raw: str | None = None,
    doc: object = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates"
    base.mkdir(parents=True, exist_ok=True)
    target = base / run_id
    target.mkdir(parents=True, exist_ok=True)
    if doc is not None:
        (target / "proposals.json").write_text(json.dumps(doc), encoding="utf-8")
        return tmp_path
    if raw is not None:
        (target / "proposals.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if items is None:
        items = [proposal()]
    (target / "proposals.json").write_text(json.dumps({"proposals": items}), encoding="utf-8")
    return tmp_path


def test_a_named_lane_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_an_empty_lane_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal("")])
    report = arm(tmp_path)
    assert len(report) == 1
    assert "143713-p1" in report[0]
    assert "empty lane" in report[0]


def test_a_whitespace_lane_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(" \t\n ")])
    assert len(arm(tmp_path)) == 1


def test_a_padded_lane_is_clean(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal("  probe  ")])
    assert arm(tmp_path) == []


def test_only_the_empty_lanes_are_flagged(tmp_path: Path) -> None:
    build(
        tmp_path,
        items=[proposal("probe", "143713-p1"), proposal("", "143713-p2"), proposal("probe", "143713-p3")],
    )
    report = arm(tmp_path)
    assert len(report) == 1
    assert "143713-p2" in report[0]


def test_a_proposal_without_a_lane_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(None)])
    assert arm(tmp_path) == []


def test_a_lane_that_is_not_a_string_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(["probe"])])
    assert arm(tmp_path) == []


def test_a_null_lane_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, items=[{"lane": None, "id": "143713-p1"}])
    assert arm(tmp_path) == []


def test_a_proposal_without_an_id_is_still_labelled(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal("", None)])
    report = arm(tmp_path)
    assert len(report) == 1
    assert "? files an empty lane" in report[0]


def test_a_proposal_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, items=["proposal", 1, None])
    assert arm(tmp_path) == []


def test_a_document_without_proposals_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"cycle": "143713"})
    assert arm(tmp_path) == []


def test_proposals_that_are_not_a_list_are_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"proposals": {"143713-p1": proposal("")}})
    assert arm(tmp_path) == []


def test_a_document_that_is_a_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc=[proposal("")])
    assert arm(tmp_path) == []


def test_an_unreadable_file_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_missing_archive_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []

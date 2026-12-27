"""A filed proposal states the relation it prices."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_filed_proposal_states_the_relation_it_prices_unbound as arm,
)


def proposal(rel: object = "lane_pN.json 的 id -> 文件名里的 N", pid: object = "143713-p1") -> dict[str, object]:
    row: dict[str, object] = {"lane": "probe", "title": "a rule", "detail": "本轮实测 171 份 0 破"}
    if rel is not None:
        row["rel"] = rel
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


def test_a_stated_relation_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_an_empty_relation_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal("")])
    report = arm(tmp_path)
    assert len(report) == 1
    assert "143713-p1" in report[0]
    assert "empty relation" in report[0]


def test_a_whitespace_relation_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(" \t\n ")])
    assert len(arm(tmp_path)) == 1


def test_a_padded_relation_is_clean(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal("  a -> b  ")])
    assert arm(tmp_path) == []


def test_only_the_empty_relations_are_flagged(tmp_path: Path) -> None:
    build(
        tmp_path,
        items=[proposal("a -> b", "143713-p1"), proposal("", "143713-p2"), proposal("a -> b", "143713-p3")],
    )
    report = arm(tmp_path)
    assert len(report) == 1
    assert "143713-p2" in report[0]


def test_a_proposal_without_a_relation_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(None)])
    assert arm(tmp_path) == []


def test_a_relation_that_is_not_a_string_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(["a -> b"])])
    assert arm(tmp_path) == []


def test_a_null_relation_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, items=[{"rel": None, "id": "143713-p1"}])
    assert arm(tmp_path) == []


def test_a_proposal_without_an_id_is_still_labelled(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal("", None)])
    report = arm(tmp_path)
    assert len(report) == 1
    assert "? files an empty relation" in report[0]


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

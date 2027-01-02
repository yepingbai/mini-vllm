"""A proposal's test_plan must say how the claim would be tested."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _test_plan_says_how_it_would_be_tested_unbound,
)


def build(tmp_path: Path, proposals: object) -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / "212302" / "proposals.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"proposals": proposals}), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, proposals: object) -> list[str]:
    return _test_plan_says_how_it_would_be_tested_unbound(build(tmp_path, proposals))


def test_a_stated_plan_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, [{"id": "212302-p1", "test_plan": "先写一条会失败的用例。"}]) == []


def test_a_list_of_steps_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, [{"id": "212302-p1", "test_plan": ["写失败用例", "再改代码"]}]) == []


def test_an_empty_plan_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "212302-p1", "test_plan": "   "}])
    assert "212302-p1" in finding
    assert "says nothing" in finding


def test_an_empty_step_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, [{"id": "212302-p1", "test_plan": ["写用例", " "]}])) == 1


def test_a_non_string_step_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, [{"id": "212302-p1", "test_plan": [7]}])) == 1


def test_a_repeated_step_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"id": "212302-p1", "test_plan": ["同一 步", "同一 步"]}])
    assert "twice" in finding


def test_whitespace_does_not_hide_a_repeat(tmp_path: Path) -> None:
    assert len(one(tmp_path, [{"id": "212302-p1", "test_plan": [" step", "step " ]}])) == 1


def test_a_single_step_list_is_read(tmp_path: Path) -> None:
    assert one(tmp_path, [{"id": "212302-p1", "test_plan": ["一步"]}]) == []


def test_a_missing_key_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [{"id": "212302-p1", "title": "只写了标题"}]) == []


def test_a_structured_plan_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [{"id": "212302-p1", "test_plan": {"steps": []}}]) == []


def test_an_unnamed_proposal_is_still_read(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, [{"test_plan": ""}])
    assert "an unnamed proposal" in finding


def test_a_document_without_a_list_of_proposals_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, 3)
    assert _test_plan_says_how_it_would_be_tested_unbound(root) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _test_plan_says_how_it_would_be_tested_unbound(root) == []

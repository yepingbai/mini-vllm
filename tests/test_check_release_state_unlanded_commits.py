"""The commits a branch has not landed are some of the ones it leads by."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _the_unlanded_commits_are_within_the_commits_ahead_unbound,
)


_MISSING: object = object()


def build(tmp_path: Path, payload: object, run_id: str = "083716") -> Path:
    path = (
        tmp_path
        / "benchmarks"
        / "results"
        / "gates"
        / run_id
        / "branch_inventory.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, payload: object) -> list[str]:
    return _the_unlanded_commits_are_within_the_commits_ahead_unbound(
        build(tmp_path, payload)
    )


def row(ahead: object = _MISSING, unlanded: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"name": "bench-dev-improved-083716-agent1"}
    if ahead is not _MISSING:
        payload["ahead"] = ahead
    if unlanded is not _MISSING:
        payload["unlanded_commits"] = unlanded
    return payload


def test_a_partial_unlanded_count_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"branches_with_code": [row(3, 1)]}) == []


def test_holding_all_the_ahead_commits_back_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"branches_with_code": [row(2, 2)]}) == []


def test_an_entirely_landed_branch_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"branches_with_code": [row(4, 0)]}) == []


def test_an_unlanded_count_past_the_lead_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"branches_with_code": [row(1, 3)]})
    assert "unlanded_commits 3 is outside the 1 commits ahead" in finding


def test_a_negative_unlanded_count_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"branches_with_code": [row(2, -1)]})
    assert "unlanded_commits -1 is outside the 2 commits ahead" in finding


def test_a_row_nested_in_a_list_is_flagged(tmp_path: Path) -> None:
    payload = {"inventory": {"with_code": [{"tip": "x"}, row(0, 2)]}}
    (finding,) = one(tmp_path, payload)
    assert "is outside the 0 commits ahead" in finding


def test_a_row_nested_in_a_dict_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"inventory": {"only": row(1, 2)}})
    assert "is outside the 1 commits ahead" in finding


def test_every_offending_row_is_reported(tmp_path: Path) -> None:
    payload = {"branches_with_code": [row(1, 2), row(0, 1)]}
    assert len(one(tmp_path, payload)) == 2


def test_a_row_without_a_lead_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"branches_with_code": [row(_MISSING, 3)]}) == []


def test_a_row_without_an_unlanded_count_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"branches_with_code": [row(1)]}) == []


def test_a_text_count_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"branches_with_code": [row("1", 3)]}) == []


def test_a_boolean_count_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"branches_with_code": [row(True, 3)]}) == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = (
        tmp_path
        / "benchmarks"
        / "results"
        / "gates"
        / "083716"
        / "branch_inventory.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([row(0, 5)]), encoding="utf-8")
    assert (
        _the_unlanded_commits_are_within_the_commits_ahead_unbound(tmp_path) == []
    )


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert (
        _the_unlanded_commits_are_within_the_commits_ahead_unbound(root) == []
    )

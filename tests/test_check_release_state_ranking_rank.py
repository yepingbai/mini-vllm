"""Two rows cannot occupy the same place in one ranking."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _no_two_rows_in_one_ranking_hold_the_same_rank_unbound,
)


_MISSING: object = object()


def build(tmp_path: Path, payload: object, run_id: str = "094247") -> Path:
    path = (
        tmp_path
        / "benchmarks"
        / "results"
        / "gates"
        / run_id
        / "ranked_doors.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, payload: object) -> list[str]:
    return _no_two_rows_in_one_ranking_hold_the_same_rank_unbound(
        build(tmp_path, payload)
    )


def row(rank: object = _MISSING, lever: str = "flash") -> dict[str, object]:
    payload: dict[str, object] = {"lever": lever}
    if rank is not _MISSING:
        payload["rank"] = rank
    return payload


def test_distinct_ranks_are_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"doors": [row(1), row(2), row(3)]}) == []


def test_a_table_that_starts_above_one_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"doors": [row(2), row(3), row(4)]}) == []


def test_a_sparse_table_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"doors": [row(1), row(5), row(9)]}) == []


def test_a_repeated_rank_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"doors": [row(1), row(2), row(2)]})
    assert "rank 2 is held by 2 rows" in finding


def test_every_repeated_rank_is_reported(tmp_path: Path) -> None:
    findings = one(tmp_path, {"doors": [row(1), row(1), row(3), row(3), row(3)]})
    assert len(findings) == 2
    assert "rank 1 is held by 2 rows" in findings[0]
    assert "rank 3 is held by 3 rows" in findings[1]


def test_rows_nested_in_a_list_are_compared(tmp_path: Path) -> None:
    payload = {"by_pool": {"all": [{"cell": "a"}, row(4), row(4)]}}
    (finding,) = one(tmp_path, payload)
    assert "rank 4 is held by 2 rows" in finding


def test_rows_nested_in_a_dict_are_compared(tmp_path: Path) -> None:
    payload = {"by_pool": {"all": row(2), "few": row(2)}}
    (finding,) = one(tmp_path, payload)
    assert "rank 2 is held by 2 rows" in finding


def test_a_row_without_a_rank_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"doors": [row(1), row(_MISSING), row(2)]}) == []


def test_a_text_rank_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"doors": [row("1"), row(1)]}) == []


def test_a_boolean_rank_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"doors": [row(True), row(1)]}) == []


def test_a_float_rank_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"doors": [row(1.0), row(1)]}) == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = (
        tmp_path
        / "benchmarks"
        / "results"
        / "gates"
        / "094247"
        / "ranked_doors.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([row(1), row(1)]), encoding="utf-8")
    assert _no_two_rows_in_one_ranking_hold_the_same_rank_unbound(tmp_path) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _no_two_rows_in_one_ranking_hold_the_same_rank_unbound(root) == []

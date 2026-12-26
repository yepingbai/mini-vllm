"""Buying more draws cannot make the study cheaper."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_study_that_draws_more_does_not_cost_less_unbound,
)


_MISSING: object = object()


def build(tmp_path: Path, payload: object, run_id: str = "090959") -> Path:
    path = (
        tmp_path
        / "benchmarks"
        / "results"
        / "gates"
        / run_id
        / "decision_frontier.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, payload: object) -> list[str]:
    return _a_study_that_draws_more_does_not_cost_less_unbound(build(tmp_path, payload))


def record(draws: object = _MISSING, cost: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"pool": "all", "bar": 1.03}
    if draws is not _MISSING:
        payload["draws"] = draws
    if cost is not _MISSING:
        payload["cost_s"] = cost
    return payload


def test_rising_cost_with_rising_draws_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"frontier": [record(1, 200.0), record(4, 800.0)]}) == []


def test_an_equal_cost_across_draw_counts_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"frontier": [record(2, 400.0), record(2, 400.0)]}) == []


def test_a_cheaper_larger_study_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"frontier": [record(1, 900.0), record(6, 200.0)]})
    assert "1 draws cost 900.0 but 6 draws cost 200.0" in finding


def test_the_order_of_the_records_does_not_matter(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"frontier": [record(6, 200.0), record(1, 900.0)]})
    assert "1 draws cost 900.0 but 6 draws cost 200.0" in finding


def test_a_pair_nested_in_a_list_is_flagged(tmp_path: Path) -> None:
    payload = {"by_pool": {"all": [{"cell": "a"}, record(2, 1200.0), record(3, 700.0)]}}
    (finding,) = one(tmp_path, payload)
    assert "2 draws cost 1200.0 but 3 draws cost 700.0" in finding


def test_a_pair_nested_in_a_dict_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"by_pool": {"all": record(1, 500.0), "few": record(5, 300.0)}})
    assert "1 draws cost 500.0 but 5 draws cost 300.0" in finding


def test_records_without_a_price_are_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"frontier": [record(1), record(6, 200.0)]}) == []


def test_records_without_a_draw_count_are_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"frontier": [record(_MISSING, 900.0), record(6, 200.0)]}) == []


def test_a_text_price_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"frontier": [record(1, "900"), record(6, 200.0)]}) == []


def test_a_boolean_draw_count_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"frontier": [record(True, 900.0), record(6, 200.0)]}) == []


def test_a_float_draw_count_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"frontier": [record(1.5, 900.0), record(6, 200.0)]}) == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = (
        tmp_path
        / "benchmarks"
        / "results"
        / "gates"
        / "090959"
        / "decision_frontier.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([record(1, 900.0), record(6, 200.0)]), encoding="utf-8")
    assert _a_study_that_draws_more_does_not_cost_less_unbound(tmp_path) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _a_study_that_draws_more_does_not_cost_less_unbound(root) == []

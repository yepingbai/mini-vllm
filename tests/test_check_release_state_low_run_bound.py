"""The number of low runs cannot exceed the number of runs."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _the_low_run_count_is_within_the_runs_it_counts_unbound


_MISSING: object = object()


def build(tmp_path: Path, payload: object, run_id: str = "073326") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "b1_episode_archive.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, payload: object) -> list[str]:
    return _the_low_run_count_is_within_the_runs_it_counts_unbound(build(tmp_path, payload))


def record(n: object = _MISSING, low_run: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"case": "decode_b8", "arm": "off"}
    if n is not _MISSING:
        payload["n"] = n
    if low_run is not _MISSING:
        payload["low_run"] = low_run
    return payload


def test_a_low_run_count_inside_the_population_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(4, 1)]}) == []


def test_a_low_run_count_equal_to_the_population_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(4, 4)]}) == []


def test_a_zero_low_run_count_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(4, 0)]}) == []


def test_a_low_run_count_above_the_population_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"rows": [record(4, 5)]})
    assert "low_run 5 is above the 4 runs" in finding


def test_a_negative_low_run_count_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"rows": [record(4, -1)]})
    assert "is below zero" in finding


def test_a_record_nested_in_a_list_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"per_case": {"decode_b1": [{"phase": "on"}, record(2, 3)]}})
    assert "is above the 2 runs" in finding


def test_a_population_without_a_low_run_count_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(4)]}) == []


def test_a_low_run_count_without_a_population_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(_MISSING, 1)]}) == []


def test_a_text_population_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record("4", 5)]}) == []


def test_a_null_low_run_count_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(4, None)]}) == []


def test_a_boolean_population_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"rows": [record(True, 2)]}) == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "073326" / "b1_episode_archive.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([record(4, 9)]), encoding="utf-8")
    assert _the_low_run_count_is_within_the_runs_it_counts_unbound(tmp_path) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _the_low_run_count_is_within_the_runs_it_counts_unbound(root) == []

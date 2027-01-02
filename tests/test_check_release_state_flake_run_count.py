"""A pytest record that reports a flake must say how many runs it spent."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    FLAKE_RUN_COUNT_GRANDFATHERED,
    _flake_record_says_how_many_runs_it_spent_unbound,
)


def build(tmp_path: Path, flake: object, run_id: str = "031743") -> Path:
    path = tmp_path / "benchmarks" / "results" / "gates" / run_id / "pytest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"cycle": run_id}
    if flake is not _MISSING:
        payload["flake"] = flake
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


class _Missing:
    pass


_MISSING = _Missing()


def one(tmp_path: Path, flake: object, run_id: str = "031743") -> list[str]:
    return _flake_record_says_how_many_runs_it_spent_unbound(build(tmp_path, flake, run_id))


def test_a_single_run_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"result": "green", "runs_this_cycle": 1}) == []


def test_two_runs_are_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"result": "green on the rerun", "runs_this_cycle": 2}) == []


def test_a_missing_key_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, _MISSING) == []


def test_a_missing_run_count_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"result": "1 failed, 4555 passed"})
    assert "how many runs it spent" in finding


def test_zero_runs_are_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"result": "green", "runs_this_cycle": 0})
    assert "how many runs it spent" in finding


def test_a_negative_run_count_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"result": "green", "runs_this_cycle": -1})
    assert "how many runs it spent" in finding


def test_a_boolean_run_count_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"result": "green", "runs_this_cycle": True})
    assert "how many runs it spent" in finding


def test_a_prose_run_count_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"result": "green", "runs_this_cycle": "two full runs"})
    assert "how many runs it spent" in finding


def test_a_null_run_count_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"result": "green", "runs_this_cycle": None})
    assert "how many runs it spent" in finding


def test_a_non_mapping_flake_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, "green on one run") == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    path = tmp_path / "benchmarks" / "results" / "gates" / "031743" / "pytest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    assert _flake_record_says_how_many_runs_it_spent_unbound(tmp_path) == []


def test_the_grandfathered_round_is_not_judged(tmp_path: Path) -> None:
    assert {"105523"} == FLAKE_RUN_COUNT_GRANDFATHERED
    assert one(tmp_path, {"result": "1 failed, 4555 passed"}, run_id="105523") == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _flake_record_says_how_many_runs_it_spent_unbound(root) == []

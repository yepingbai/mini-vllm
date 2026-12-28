"""A comparison's config states the number of rounds the file carries."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_comparison_s_config_states_the_rounds_it_carries_unbound as arm,
)


def build(
    tmp_path: Path,
    doc: dict[str, object] | None = None,
    run_id: str = "090703",
    raw: str | None = None,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "comparison.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if doc is None:
        doc = {"config": {"rounds": 2}, "rounds": [{"round": 1}, {"round": 2}]}
    (base / "comparison.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_config_that_states_its_two_rounds_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_comparison_with_no_config_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"rounds": [{"round": 1}]})
    assert arm(tmp_path) == []


def test_a_config_that_is_not_a_mapping_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"config": "4 rounds", "rounds": [{"round": 1}]})
    assert arm(tmp_path) == []


def test_a_rounds_field_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"config": {"rounds": 4}, "rounds": 4})
    assert arm(tmp_path) == []


def test_a_config_without_a_round_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"config": {"reps": 1}, "rounds": [{"round": 1}]})
    assert arm(tmp_path) == []


def test_a_round_count_stated_as_text_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"config": {"rounds": "4"}, "rounds": [{"round": 1}]})
    assert arm(tmp_path) == []


def test_a_round_count_stated_as_a_boolean_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"config": {"rounds": True}, "rounds": [{"round": 1}]})
    assert arm(tmp_path) == []


def test_a_config_that_overstates_its_rounds_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"config": {"rounds": 4}, "rounds": [{"round": 1}, {"round": 2}, {"round": 3}]})
    report = arm(tmp_path)
    assert len(report) == 1
    assert "comparison.json" in report[0]


def test_a_config_that_understates_its_rounds_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"config": {"rounds": 1}, "rounds": [{"round": 1}, {"round": 2}]})
    assert len(arm(tmp_path)) == 1


def test_the_message_names_the_run(tmp_path: Path) -> None:
    build(tmp_path, doc={"config": {"rounds": 4}, "rounds": [{"round": 1}]})
    assert "gates/090703/" in arm(tmp_path)[0]


def test_the_message_carries_both_counts(tmp_path: Path) -> None:
    build(tmp_path, doc={"config": {"rounds": 4}, "rounds": [{"round": 1}]})
    message = arm(tmp_path)[0]
    assert "rounds=4" in message
    assert "1 rounds" in message


def test_an_empty_rounds_list_with_zero_stated_is_clean(tmp_path: Path) -> None:
    build(tmp_path, doc={"config": {"rounds": 0}, "rounds": []})
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_corrupt_comparison_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    build(tmp_path, doc={"config": {"rounds": 4}, "rounds": [{"round": 1}]}, run_id="090703-r2")
    report = arm(tmp_path)
    assert len(report) == 1
    assert "gates/090703-r2/" in report[0]


def test_a_comparison_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="[]")
    assert arm(tmp_path) == []

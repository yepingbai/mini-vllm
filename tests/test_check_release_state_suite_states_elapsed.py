"""A suite states the seconds it took as a positive number."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _a_suite_states_the_time_it_took_unbound as arm

RUN = "122541"


def build(tmp_path: Path, doc: object = None, run_id: str = RUN, raw: str | None = None) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (base / "pytest.json").write_text(raw, encoding="utf-8")
        return tmp_path
    if doc is None:
        doc = {"elapsed_s": 864.43, "passed": 8654}
    (base / "pytest.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_suite_that_states_a_positive_time_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_a_zero_time_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"elapsed_s": 0})
    report = arm(tmp_path)
    assert len(report) == 1
    assert RUN in report[0]


def test_a_negative_time_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"elapsed_s": -3.5})
    assert len(arm(tmp_path)) == 1


def test_a_zero_float_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"elapsed_s": 0.0})
    assert len(arm(tmp_path)) == 1


def test_a_null_time_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"elapsed_s": None})
    assert len(arm(tmp_path)) == 1


def test_a_string_time_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"elapsed_s": "864s"})
    assert len(arm(tmp_path)) == 1


def test_a_boolean_time_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"elapsed_s": True})
    assert len(arm(tmp_path)) == 1


def test_a_list_time_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, doc={"elapsed_s": [1.0]})
    assert len(arm(tmp_path)) == 1


def test_a_small_positive_time_is_clean(tmp_path: Path) -> None:
    build(tmp_path, doc={"elapsed_s": 0.25})
    assert arm(tmp_path) == []


def test_an_integer_time_is_clean(tmp_path: Path) -> None:
    build(tmp_path, doc={"elapsed_s": 61})
    assert arm(tmp_path) == []


def test_a_suite_without_the_key_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, doc={"passed": 1})
    assert arm(tmp_path) == []


def test_a_suite_that_is_not_json_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, raw="{oops")
    assert arm(tmp_path) == []


def test_a_suite_that_is_not_a_mapping_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, raw="[]")
    assert arm(tmp_path) == []


def test_only_the_suite_that_breaks_is_named(tmp_path: Path) -> None:
    build(tmp_path)
    build(tmp_path, run_id="122542", doc={"elapsed_s": 0})
    report = arm(tmp_path)
    assert len(report) == 1
    assert report[0].startswith("122542")


def test_a_tree_with_no_gates_is_clean(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True, exist_ok=True)
    assert arm(tmp_path) == []

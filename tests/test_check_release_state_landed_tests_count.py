"""A decision's landed test count is the one the round's suite measured."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_landed_tests_count_is_the_one_the_round_measured_unbound as arm,
)

RUN = "172953"


def build(
    tmp_path: Path,
    added: object = None,
    new_tests: object = None,
    approved: object = None,
    landed: object = None,
    run_id: str = RUN,
    recorded: bool = True,
) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    if approved is None:
        if landed is None:
            landed = {"commit": "0" * 40, "files": [], "tests_added": added}
        approved = {"id": f"{run_id}-p4", "landed": landed, "title": "t"}
    (base / "proposals_decision.json").write_text(
        json.dumps({"approved": approved}), encoding="utf-8"
    )
    if recorded:
        suite: dict[str, object] = {"passed": 1}
        if new_tests is not None:
            suite["new_tests"] = new_tests
        (base / "pytest.json").write_text(json.dumps(suite), encoding="utf-8")
    return tmp_path


def test_a_count_that_matches_the_suite_is_clean(tmp_path: Path) -> None:
    build(tmp_path, added=15, new_tests=15)
    assert arm(tmp_path) == []


def test_a_count_with_no_suite_record_is_clean(tmp_path: Path) -> None:
    build(tmp_path, added=15, recorded=False)
    assert arm(tmp_path) == []


def test_a_suite_that_counts_no_new_tests_is_clean(tmp_path: Path) -> None:
    build(tmp_path, added=15)
    assert arm(tmp_path) == []


def test_a_count_that_disagrees_with_the_suite_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, added=15, new_tests=9)
    bad = arm(tmp_path)
    assert len(bad) == 1 and "landed 15" in bad[0] and "counts 9" in bad[0]


def test_a_zero_count_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, added=0, new_tests=0)
    bad = arm(tmp_path)
    assert len(bad) == 1 and "landed 0 new tests" in bad[0]


def test_a_negative_count_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, added=-3)
    bad = arm(tmp_path)
    assert len(bad) == 1 and "-3" in bad[0]


def test_a_string_count_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, added="15", new_tests=15)
    assert len(arm(tmp_path)) == 1


def test_a_float_count_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, added=15.0, new_tests=15)
    assert len(arm(tmp_path)) == 1


def test_a_boolean_count_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, added=True)
    assert len(arm(tmp_path)) == 1


def test_a_missing_count_is_clean(tmp_path: Path) -> None:
    build(tmp_path, added=None, new_tests=15)
    assert arm(tmp_path) == []


def test_an_approved_id_as_a_string_is_clean(tmp_path: Path) -> None:
    build(tmp_path, approved=f"{RUN}-p4", new_tests=15)
    assert arm(tmp_path) == []


def test_no_landed_object_is_clean(tmp_path: Path) -> None:
    build(tmp_path, approved={"id": f"{RUN}-p4"}, new_tests=15)
    assert arm(tmp_path) == []


def test_a_suite_that_is_not_an_object_is_clean(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / RUN
    base.mkdir(parents=True, exist_ok=True)
    (base / "proposals_decision.json").write_text(
        json.dumps({"approved": {"landed": {"tests_added": 15}}}), encoding="utf-8"
    )
    (base / "pytest.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_report_names_the_round_it_disagrees_about(tmp_path: Path) -> None:
    build(tmp_path, added=4, new_tests=5)
    bad = arm(tmp_path)
    assert len(bad) == 1 and bad[0].startswith(f"{RUN} ")

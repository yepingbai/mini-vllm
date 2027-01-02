"""A proposal breaks no more records than it binds."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_proposal_breaks_no_more_than_it_binds_unbound as arm,
)

RUN = "204144"


def build(tmp_path: Path, proposals: object = None, run_id: str = RUN) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / run_id
    base.mkdir(parents=True, exist_ok=True)
    doc: dict[str, object] = {"cycle": run_id}
    if proposals is not None:
        doc["proposals"] = proposals
    (base / "proposals.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_candidate_that_breaks_nothing_is_clean(tmp_path: Path) -> None:
    build(tmp_path, [{"id": f"{RUN}-p4", "binds": 339, "breaks": 0}])
    assert arm(tmp_path) == []


def test_a_candidate_that_breaks_some_of_what_it_binds_is_clean(tmp_path: Path) -> None:
    build(tmp_path, [{"id": f"{RUN}-p1", "binds": 322, "breaks": 10}])
    assert arm(tmp_path) == []


def test_breaking_every_record_it_binds_is_clean(tmp_path: Path) -> None:
    build(tmp_path, [{"id": f"{RUN}-p2", "binds": 42, "breaks": 42}])
    assert arm(tmp_path) == []


def test_a_zero_population_with_zero_breaks_is_clean(tmp_path: Path) -> None:
    build(tmp_path, [{"binds": 0, "breaks": 0}])
    assert arm(tmp_path) == []


def test_a_proposal_with_no_counts_is_clean(tmp_path: Path) -> None:
    build(tmp_path, [{"id": f"{RUN}-p3"}])
    assert arm(tmp_path) == []


def test_a_proposal_that_is_not_an_object_is_clean(tmp_path: Path) -> None:
    build(tmp_path, ["binds 3 breaks 4"])
    assert arm(tmp_path) == []


def test_a_string_count_is_clean(tmp_path: Path) -> None:
    build(tmp_path, [{"binds": "3", "breaks": "4"}])
    assert arm(tmp_path) == []


def test_a_boolean_count_is_clean(tmp_path: Path) -> None:
    build(tmp_path, [{"binds": True, "breaks": False}])
    assert arm(tmp_path) == []


def test_only_one_count_present_is_clean(tmp_path: Path) -> None:
    build(tmp_path, [{"binds": 5}])
    assert arm(tmp_path) == []


def test_more_breaks_than_binds_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, [{"id": f"{RUN}-p4", "binds": 2, "breaks": 4}])
    bad = arm(tmp_path)
    assert len(bad) == 1 and "breaking 4 of the 2 records" in bad[0]


def test_one_break_over_the_population_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, [{"id": f"{RUN}-p1", "binds": 10, "breaks": 11}])
    assert len(arm(tmp_path)) == 1


def test_a_negative_count_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, [{"binds": -1, "breaks": 0}])
    bad = arm(tmp_path)
    assert len(bad) == 1 and "count below zero" in bad[0]


def test_another_round_breaking_more_than_it_binds_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, [{"id": "190211-p1", "binds": 3, "breaks": 9}], run_id="190211")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "190211" in bad[0]


def test_a_proposals_field_that_is_not_a_list_is_clean(tmp_path: Path) -> None:
    build(tmp_path, {"binds": 2, "breaks": 9})
    assert arm(tmp_path) == []


def test_a_tree_with_no_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []

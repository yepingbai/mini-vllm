"""Every filed proposal binds at least one archived record."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_proposal_binds_at_least_one_archived_record_unbound as arm,
)


def proposal(binds: object = 44, pid: object = "p1") -> dict[str, object]:
    return {"id": pid, "binds": binds, "breaks": 0}


def build(tmp_path: Path, items: object = None, name: str = "101530", raw: object = None) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    if items is None:
        items = [proposal()]
    text = raw if raw is not None else json.dumps({"proposals": items})
    (base / "proposals.json").write_text(text, encoding="utf-8")
    return tmp_path


def test_a_bound_set_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_an_empty_bound_set_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(0)])
    report = arm(tmp_path)
    assert len(report) == 1
    assert "binds 0 record(s)" in report[0]


def test_a_negative_bound_set_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(-3)])
    report = arm(tmp_path)
    assert len(report) == 1
    assert "binds -3 record(s)" in report[0]


def test_the_finding_names_the_proposal_it_read(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(44, "p1"), proposal(0, "p7")])
    report = arm(tmp_path)
    assert "p7 binds 0" in report[0]


def test_a_proposal_without_an_id_is_named_by_a_placeholder(tmp_path: Path) -> None:
    build(tmp_path, items=[{"binds": 0}])
    report = arm(tmp_path)
    assert "? binds 0" in report[0]


def test_a_bound_count_that_is_a_float_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(0.0)])
    assert arm(tmp_path) == []


def test_a_bound_count_that_is_a_text_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal("44")])
    assert arm(tmp_path) == []


def test_a_boolean_bound_count_is_not_a_count(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(False)])
    assert arm(tmp_path) == []


def test_a_proposal_without_a_bound_count_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, items=[{"id": "p1", "breaks": 0}])
    assert arm(tmp_path) == []


def test_a_proposal_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, items=[0])
    assert arm(tmp_path) == []


def test_a_document_without_a_proposal_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, raw=json.dumps({"cycle": "101530"}))
    assert arm(tmp_path) == []


def test_a_proposal_list_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, raw=json.dumps({"proposals": {"p1": 0}}))
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_tree_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_unparseable_filing_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_every_empty_bound_set_of_every_run_is_reported(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(0, "p1")], name="101530")
    build(tmp_path, items=[proposal(44, "p1"), proposal(0, "p2"), proposal(-1, "p3")], name="101531")
    report = arm(tmp_path)
    assert len(report) == 3
    assert sum("gates/101530/" in line for line in report) == 1
    assert sum("gates/101531/" in line for line in report) == 2

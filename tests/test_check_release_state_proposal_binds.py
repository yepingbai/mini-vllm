"""A proposal reds no more records than its rule binds."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_proposal_cannot_break_more_records_than_it_binds_unbound as arm,
)


def proposal(pid: object = "100000-p1", binds: object = 10, breaks: object = 3) -> dict[str, object]:
    item: dict[str, object] = {"binds": binds, "breaks": breaks}
    if pid is not None:
        item["id"] = pid
    return item


def build(tmp_path: Path, items: object = None, name: str = "100000", raw: object = None) -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    payload = {"proposals": [proposal()] if items is None else items}
    if raw is None:
        (base / "proposals.json").write_text(json.dumps(payload), encoding="utf-8")
    else:
        (base / "proposals.json").write_text(raw, encoding="utf-8")
    return tmp_path


def test_a_census_inside_its_bound_set_is_clean(tmp_path: Path) -> None:
    build(tmp_path, name="100000")
    build(tmp_path, items=[proposal("100001-p1", 7, 0)], name="100001")
    assert arm(tmp_path) == []


def test_breaking_exactly_as_many_as_it_binds_is_clean(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(binds=5, breaks=5)])
    assert arm(tmp_path) == []


def test_breaking_more_than_it_binds_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(binds=3, breaks=4)])
    report = arm(tmp_path)
    assert len(report) == 1
    assert "100000-p1 reds 4 record(s) after binding 3" in report[0]


def test_the_finding_names_the_run_it_was_filed_under(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal("100000-p2", 1, 9)], name="100000")
    assert "gates/100000/proposals.json" in arm(tmp_path)[0]


def test_a_proposal_without_binds_is_not_judged(tmp_path: Path) -> None:
    item = {"id": "100000-p1", "breaks": 9}
    build(tmp_path, items=[item])
    assert arm(tmp_path) == []


def test_a_proposal_without_breaks_is_not_judged(tmp_path: Path) -> None:
    item = {"id": "100000-p1", "binds": 1}
    build(tmp_path, items=[item])
    assert arm(tmp_path) == []


def test_a_boolean_binds_is_not_a_count(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(binds=True, breaks=4)])
    assert arm(tmp_path) == []


def test_a_boolean_breaks_is_not_a_count(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(binds=1, breaks=False)])
    assert arm(tmp_path) == []


def test_a_proposals_field_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, items={"100000-p1": {"binds": 1, "breaks": 9}})
    assert arm(tmp_path) == []


def test_a_proposal_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, items=["100000-p1", 3, None])
    assert arm(tmp_path) == []


def test_a_proposal_without_an_id_is_still_judged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(None, 2, 5)])
    report = arm(tmp_path)
    assert len(report) == 1
    assert "? reds 5 record(s) after binding 2" in report[0]


def test_an_archive_without_a_gates_tree_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_unparseable_filing_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_filing_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    build(tmp_path, raw=json.dumps([proposal(binds=1, breaks=9)]))
    assert arm(tmp_path) == []


def test_every_breaking_proposal_of_every_run_is_reported(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal("100000-p1", 1, 2)], name="100000")
    build(tmp_path, items=[proposal("100001-p1", 4, 9), proposal("100001-p2", 6, 7)], name="100001")
    report = arm(tmp_path)
    assert len(report) == 3
    assert sum("gates/100000/" in line for line in report) == 1
    assert sum("gates/100001/" in line for line in report) == 2

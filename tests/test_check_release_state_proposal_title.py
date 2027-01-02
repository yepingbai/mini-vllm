"""Every filed proposal titles the rule it prices."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_filed_proposal_titles_the_rule_it_prices_unbound as arm,
)


def proposal(title: object = "每 token 中位数含首 token 等待", pid: object = "p1") -> dict[str, object]:
    row: dict[str, object] = {"id": pid, "binds": 44, "breaks": 0}
    if title is not None:
        row["title"] = title
    return row


def build(tmp_path: Path, items: object = None, raw: object = None, name: str = "114248") -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    if items is None:
        items = [proposal()]
    text = raw if raw is not None else json.dumps({"proposals": items})
    (base / "proposals.json").write_text(text, encoding="utf-8")
    return tmp_path


def test_a_titled_proposal_is_clean(tmp_path: Path) -> None:
    build(tmp_path)
    assert arm(tmp_path) == []


def test_an_empty_title_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal("")])
    report = arm(tmp_path)
    assert len(report) == 1
    assert "empty title" in report[0]


def test_a_whitespace_title_is_flagged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal("   \t\n")])
    report = arm(tmp_path)
    assert len(report) == 1
    assert "p1" in report[0]


def test_a_proposal_without_a_title_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(None)])
    assert arm(tmp_path) == []


def test_a_non_string_title_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(17)])
    assert arm(tmp_path) == []


def test_a_list_title_is_not_judged(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal(["a"])])
    assert arm(tmp_path) == []


def test_two_untitled_proposals_are_both_reported(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal("", pid="p1"), proposal("  ", pid="p2")])
    report = arm(tmp_path)
    assert len(report) == 2
    assert any("p1" in line for line in report) and any("p2" in line for line in report)


def test_an_untitled_entry_without_an_id_is_still_reported(tmp_path: Path) -> None:
    row = {"binds": 3, "breaks": 0, "title": ""}
    build(tmp_path, items=[row])
    report = arm(tmp_path)
    assert len(report) == 1
    assert "? files an empty title" in report[0]


def test_the_path_names_the_run(tmp_path: Path) -> None:
    build(tmp_path, items=[proposal("")], name="091111")
    report = arm(tmp_path)
    assert report[0].startswith("gates/091111/proposals.json:")


def test_a_document_that_is_not_an_object_is_ignored(tmp_path: Path) -> None:
    build(tmp_path, raw="[1, 2]")
    assert arm(tmp_path) == []


def test_a_document_without_a_proposal_list_is_ignored(tmp_path: Path) -> None:
    build(tmp_path, raw=json.dumps({"proposals": "nope"}))
    assert arm(tmp_path) == []


def test_an_entry_that_is_not_an_object_is_ignored(tmp_path: Path) -> None:
    build(tmp_path, items=["p1"])
    assert arm(tmp_path) == []


def test_an_unreadable_document_is_ignored(tmp_path: Path) -> None:
    build(tmp_path, raw="{not json")
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_only_proposal_files_are_read(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "114248"
    base.mkdir(parents=True)
    (base / "no_gate.json").write_text(json.dumps({"title": ""}), encoding="utf-8")
    assert arm(tmp_path) == []

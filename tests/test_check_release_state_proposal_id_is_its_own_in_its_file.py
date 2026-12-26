"""Tests for the proposal-id-is-its-own-in-its-file arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _proposal_id_is_its_own_in_its_file_unbound as arm,
)


def _write(root: Path, proposals: object, name: str = "023730") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "proposals.json").write_text(
        json.dumps({"proposals": proposals}), encoding="utf-8"
    )


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_distinct_ids_are_silent(tmp_path: Path) -> None:
    _write(tmp_path, [{"id": "a"}, {"id": "b"}, {"id": "c"}])
    assert arm(tmp_path) == []


def test_one_proposal_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [{"id": "only"}])
    assert arm(tmp_path) == []


def test_a_repeated_id_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [{"id": "a"}, {"id": "a"}])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "'a'" in bad[0]
    assert "2 times" in bad[0]


def test_three_of_one_id_are_counted(tmp_path: Path) -> None:
    _write(tmp_path, [{"id": "a"}, {"id": "a"}, {"id": "a"}])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "3 times" in bad[0]


def test_each_repeated_id_is_its_own_line(tmp_path: Path) -> None:
    _write(tmp_path, [{"id": "a"}, {"id": "a"}, {"id": "b"}, {"id": "b"}])
    bad = arm(tmp_path)
    assert len(bad) == 2


def test_entries_without_ids_are_not_judged(tmp_path: Path) -> None:
    _write(tmp_path, [{"title": "one"}, {"title": "two"}, {"title": "one"}])
    assert arm(tmp_path) == []


def test_mixed_entries_only_judge_the_ids_present(tmp_path: Path) -> None:
    _write(tmp_path, [{"id": "a"}, {"title": "x"}, {"id": "a"}, {"title": "x"}])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "'a'" in bad[0]


def test_an_empty_string_id_is_not_judged(tmp_path: Path) -> None:
    _write(tmp_path, [{"id": ""}, {"id": ""}])
    assert arm(tmp_path) == []


def test_a_proposals_list_that_is_not_a_list_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "023730"
    folder.mkdir(parents=True)
    (folder / "proposals.json").write_text(json.dumps({"proposals": {"a": 1}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "023730"
    folder.mkdir(parents=True)
    (folder / "proposals.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_gate_without_a_proposals_file_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "gates" / "023730").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_proposal_id_is_its_own_in_its_file_unbound(root)" in text
    assert "bad_proposal_id_is_its_own_in_its_file" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "two proposals in one record answer to the same id" in text

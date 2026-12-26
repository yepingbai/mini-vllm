"""Tests for the proposal file list uniqueness arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _proposal_files_are_unique_unbound as arm  # noqa: E402


def _filed(root: Path, run: str, proposals) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "proposals.json").write_text(json.dumps(proposals), encoding="utf-8")


def _doc(*proposals):
    return {"run_id": "124748", "proposals": list(proposals)}


def _proposal(files, ident="p1"):
    return {"id": f"124748-{ident}", "files": files, "timed_path_touched": False}


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_proposal_without_files_is_ignored(tmp_path: Path) -> None:
    _filed(tmp_path, "124748", _doc({"id": "124748-p1"}))
    assert arm(tmp_path) == []


def test_an_empty_file_list_is_ignored(tmp_path: Path) -> None:
    _filed(tmp_path, "124748", _doc(_proposal([])))
    assert arm(tmp_path) == []


def test_a_distinct_pair_of_files_is_silent(tmp_path: Path) -> None:
    _filed(tmp_path, "124748", _doc(_proposal(["scripts/a.py", "tests/test_a.py"])))
    assert arm(tmp_path) == []


def test_a_single_file_is_silent(tmp_path: Path) -> None:
    _filed(tmp_path, "124748", _doc(_proposal(["scripts/a.py"])))
    assert arm(tmp_path) == []


def test_a_repeated_file_is_one_finding(tmp_path: Path) -> None:
    _filed(tmp_path, "124748", _doc(_proposal(["scripts/a.py", "scripts/a.py"])))
    bad = arm(tmp_path)
    assert len(bad) == 1 and "scripts/a.py" in bad[0]


def test_a_triple_repeat_names_the_path_once(tmp_path: Path) -> None:
    _filed(tmp_path, "124748",
           _doc(_proposal(["scripts/a.py", "scripts/a.py", "scripts/a.py"])))
    bad = arm(tmp_path)
    assert len(bad) == 1 and bad[0].count("scripts/a.py") == 1


def test_two_repeats_are_named_together(tmp_path: Path) -> None:
    _filed(tmp_path, "124748",
           _doc(_proposal(["scripts/a.py", "tests/test_a.py", "scripts/a.py", "tests/test_a.py"])))
    bad = arm(tmp_path)
    assert len(bad) == 1 and "scripts/a.py" in bad[0] and "tests/test_a.py" in bad[0]


def test_entries_that_are_not_strings_are_not_counted(tmp_path: Path) -> None:
    _filed(tmp_path, "124748", _doc(_proposal(["scripts/a.py", 3, None])))
    assert arm(tmp_path) == []


def test_a_blank_entry_does_not_repeat_a_path(tmp_path: Path) -> None:
    _filed(tmp_path, "124748", _doc(_proposal(["  ", "scripts/a.py", "  "])))
    assert arm(tmp_path) == []


def test_a_repeat_inside_one_of_two_proposals_is_one_finding(tmp_path: Path) -> None:
    _filed(tmp_path, "124748",
           _doc(_proposal(["scripts/a.py"], "p1"),
                _proposal(["scripts/b.py", "scripts/b.py"], "p2")))
    bad = arm(tmp_path)
    assert len(bad) == 1 and "124748-p2" in bad[0]


def test_two_proposals_listing_the_same_file_are_silent(tmp_path: Path) -> None:
    _filed(tmp_path, "124748",
           _doc(_proposal(["scripts/a.py"], "p1"), _proposal(["scripts/a.py"], "p2")))
    assert arm(tmp_path) == []


def test_a_list_shaped_document_is_refused_by_the_reader(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "124748"
    folder.mkdir(parents=True)
    (folder / "proposals.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_proposal_files_are_unique_unbound(root)" in text
    assert "bad_proposal_files_are_unique" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a proposal lists the same file more than once" in text

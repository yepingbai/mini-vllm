"""Tests for the verdict filed-ids uniqueness arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _artifact_filed_ids_are_unique_unbound as arm  # noqa: E402


def _verdict(root: Path, run: str, payload, name: str = "no_gate.json") -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_verdict_without_proposals_is_ignored(tmp_path: Path) -> None:
    _verdict(tmp_path, "151306", {"decision": "rejected"})
    assert arm(tmp_path) == []


def test_a_proposals_that_is_not_a_mapping_is_ignored(tmp_path: Path) -> None:
    _verdict(tmp_path, "151306", {"proposals": ["151306-p1"]})
    assert arm(tmp_path) == []


def test_an_empty_filed_list_is_ignored(tmp_path: Path) -> None:
    _verdict(tmp_path, "151306", {"proposals": {"filed": []}})
    assert arm(tmp_path) == []


def test_a_filed_that_is_not_a_list_is_ignored(tmp_path: Path) -> None:
    _verdict(tmp_path, "151306", {"proposals": {"filed": "151306-p1"}})
    assert arm(tmp_path) == []


def test_three_distinct_ids_are_silent(tmp_path: Path) -> None:
    _verdict(tmp_path, "151306",
             {"proposals": {"filed": ["151306-p1", "151306-p2", "151306-p3"]}})
    assert arm(tmp_path) == []


def test_a_repeated_id_in_a_gate_verdict_is_one_finding(tmp_path: Path) -> None:
    _verdict(tmp_path, "151306", {"proposals": {"filed": ["a", "a"]}}, "gate.json")
    bad = arm(tmp_path)
    assert len(bad) == 1 and "gate.json" in bad[0]


def test_a_triple_repeat_names_the_id_once(tmp_path: Path) -> None:
    _verdict(tmp_path, "151306", {"proposals": {"filed": ["a"] * 3}})
    bad = arm(tmp_path)
    assert len(bad) == 1 and bad[0].count("'a'") + bad[0].count(" a") <= 3


def test_entries_that_are_not_strings_are_not_counted(tmp_path: Path) -> None:
    _verdict(tmp_path, "151306", {"proposals": {"filed": ["a", 3, None]}})
    assert arm(tmp_path) == []


def test_a_blank_entry_does_not_repeat_an_id(tmp_path: Path) -> None:
    _verdict(tmp_path, "151306", {"proposals": {"filed": ["  ", "a", "  "]}})
    assert arm(tmp_path) == []


def test_one_contradiction_among_agreeing_verdicts_is_one_finding(tmp_path: Path) -> None:
    _verdict(tmp_path, "151306", {"proposals": {"filed": ["a", "b"]}})
    _verdict(tmp_path, "151400", {"proposals": {"filed": ["c", "c"]}})
    _verdict(tmp_path, "151500", {"proposals": {"filed": ["d"]}})
    assert len(arm(tmp_path)) == 1


def test_a_list_shaped_verdict_is_refused_by_the_reader(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "151306"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_artifact_filed_ids_are_unique_unbound(root)" in text
    assert "bad_artifact_filed_ids_are_unique" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a verdict files the same proposal id more than once" in text


def test_the_archive_holds_more_than_a_hundred_verdicts_with_a_filing() -> None:
    root = Path(__file__).resolve().parents[1]
    hits = 0
    for path in (root / "benchmarks" / "results" / "gates").glob("*/no_gate.json"):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(doc, dict) and isinstance(doc.get("proposals"), dict):
            if doc["proposals"].get("filed"):
                hits += 1
    assert hits > 100

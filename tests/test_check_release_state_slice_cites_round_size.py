"""Tests for the slice-citation arm: the cited round ran the size it is cited for."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_slice_names_the_round_whose_suite_it_extended_unbound


def write_suite(root: Path, run_id: str, scope: object, files: object) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    doc = {"cycle": run_id}
    if scope is not None:
        doc["scope"] = scope
    if files is not None:
        doc["files"] = files
    (gates / "pytest.json").write_text(json.dumps(doc), encoding="utf-8")


def test_a_citation_of_the_size_that_round_ran_is_silent(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", "the 594 files round 104922 ran plus a module", 594)
    write_suite(tmp_path, "111048", "the 594 files round 104922 ran plus this round's module", 595)
    assert arm(tmp_path) == []


def test_a_citation_of_another_size_is_reported(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", "the 500 files round 000755 ran plus a module", 590)
    write_suite(tmp_path, "111048", "the 594 files round 104922 ran plus this round's module", 595)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "111048" in bad[0]
    assert "104922" in bad[0]
    assert "594" in bad[0]
    assert "590" in bad[0]


def test_the_cited_round_is_read_not_assumed(tmp_path: Path) -> None:
    write_suite(tmp_path, "000755", "the 500 files round 000755 ran", 500)
    write_suite(tmp_path, "111048", "the 600 files round 000755 ran", 601)
    assert len(arm(tmp_path)) == 1


def test_a_scope_naming_no_round_is_skipped(tmp_path: Path) -> None:
    write_suite(tmp_path, "111048", "the 594 files the previous round ran plus a module", 595)
    assert arm(tmp_path) == []


def test_a_scope_naming_no_count_is_skipped(tmp_path: Path) -> None:
    write_suite(tmp_path, "111048", "the previous slice plus a module", 595)
    assert arm(tmp_path) == []


def test_a_missing_scope_is_skipped(tmp_path: Path) -> None:
    write_suite(tmp_path, "111048", None, 595)
    assert arm(tmp_path) == []


def test_a_blank_scope_is_skipped(tmp_path: Path) -> None:
    write_suite(tmp_path, "111048", "   ", 595)
    assert arm(tmp_path) == []


def test_a_non_string_scope_is_skipped(tmp_path: Path) -> None:
    write_suite(tmp_path, "111048", ["the 594 files round 104922 ran"], 595)
    assert arm(tmp_path) == []


def test_a_missing_cited_round_is_skipped(tmp_path: Path) -> None:
    write_suite(tmp_path, "111048", "the 594 files round 999999 ran", 595)
    assert arm(tmp_path) == []


def test_a_cited_round_without_files_is_skipped(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", None, None)
    write_suite(tmp_path, "111048", "the 594 files round 104922 ran", 595)
    assert arm(tmp_path) == []


def test_a_cited_round_with_non_integer_files_is_skipped(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", None, "594 files")
    write_suite(tmp_path, "111048", "the 594 files round 104922 ran", 595)
    assert arm(tmp_path) == []


def test_a_cited_round_with_boolean_files_is_skipped(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", None, True)
    write_suite(tmp_path, "111048", "the 594 files round 104922 ran", 595)
    assert arm(tmp_path) == []


def test_a_cited_round_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", None, None)
    gates = tmp_path / "benchmarks" / "results" / "gates" / "104922"
    (gates / "pytest.json").write_text(json.dumps([594]), encoding="utf-8")
    write_suite(tmp_path, "111048", "the 594 files round 104922 ran", 595)
    assert arm(tmp_path) == []


def test_a_round_with_a_hyphen_is_read(tmp_path: Path) -> None:
    write_suite(tmp_path, "231008-r2", None, 620)
    write_suite(tmp_path, "111048", "the 620 files round 231008-r2 ran", 621)
    assert arm(tmp_path) == []


def test_a_hyphenated_round_with_another_size_is_reported(tmp_path: Path) -> None:
    write_suite(tmp_path, "231008-r2", None, 618)
    write_suite(tmp_path, "111048", "the 620 files round 231008-r2 ran", 621)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "231008-r2" in bad[0]


def test_the_grandfathered_citation_is_silent(tmp_path: Path) -> None:
    write_suite(tmp_path, "010218", None, 578)
    write_suite(tmp_path, "020536", "the 579 files round 010218 ran", 580)
    assert arm(tmp_path) == []


def test_the_cited_size_is_read_as_a_number(tmp_path: Path) -> None:
    write_suite(tmp_path, "104922", None, 594)
    write_suite(tmp_path, "111048", "the 0594 files round 104922 ran", 595)
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []

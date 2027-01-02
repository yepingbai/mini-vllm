"""Tests for the slice-superset arm: the suite only grows."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._no_module_leaves_the_slice_between_rounds_unbound

A = "tests/test_alpha.py"
B = "tests/test_beta.py"
C = "tests/test_gamma.py"


def write_record(root: Path, run_id: str, files: object) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    path = gates / "pytest.json"
    path.write_text(json.dumps({"files": files, "passed": 1}), encoding="utf-8")
    return path


def test_a_growing_suite_is_silent(tmp_path: Path) -> None:
    write_record(tmp_path, "030618", [A])
    write_record(tmp_path, "033645", [A, B])
    assert arm(tmp_path) == []


def test_a_repeated_suite_is_silent(tmp_path: Path) -> None:
    write_record(tmp_path, "030618", [A, B])
    write_record(tmp_path, "033645", [A, B])
    assert arm(tmp_path) == []


def test_a_module_the_next_round_dropped_is_reported(tmp_path: Path) -> None:
    write_record(tmp_path, "030618", [A, B])
    write_record(tmp_path, "033645", [A])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "test_beta.py" in bad[0]
    assert "030618" in bad[0]
    assert "033645" in bad[0]


def test_one_report_per_lost_module(tmp_path: Path) -> None:
    write_record(tmp_path, "030618", [A, B, C])
    write_record(tmp_path, "033645", [A])
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert any("test_beta.py" in b for b in bad)
    assert any("test_gamma.py" in b for b in bad)


def test_the_message_says_the_slice_only_grows(tmp_path: Path) -> None:
    write_record(tmp_path, "030618", [A, B])
    write_record(tmp_path, "033645", [A])
    assert "the slice only grows" in arm(tmp_path)[0]


def test_the_order_is_the_directory_name_not_the_number_in_the_file(tmp_path: Path) -> None:
    write_record(tmp_path, "030618", [A, B])
    write_record(tmp_path, "033645", [A])
    # A record whose own body claims an earlier round is still read where it sits.
    write_record(tmp_path, "041008", [A, B])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "033645" in bad[0]


def test_every_pair_is_read_not_only_the_newest(tmp_path: Path) -> None:
    write_record(tmp_path, "030618", [A, B])
    write_record(tmp_path, "033645", [A])
    write_record(tmp_path, "041008", [A, C])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "030618" in bad[0]
    # The pair after it is read too: make it lose C and the newest round names it.
    write_record(tmp_path, "050000", [A])
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert any("041008" in b for b in bad)


def test_the_first_record_has_nothing_before_it(tmp_path: Path) -> None:
    write_record(tmp_path, "030618", [A, B])
    assert arm(tmp_path) == []


def test_a_gate_directory_without_a_record_is_skipped(tmp_path: Path) -> None:
    write_record(tmp_path, "030618", [A, B])
    (tmp_path / "benchmarks" / "results" / "gates" / "033645").mkdir(parents=True)
    write_record(tmp_path, "041008", [A])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "041008" in bad[0]


def test_a_record_without_a_file_list_is_not_judged(tmp_path: Path) -> None:
    write_record(tmp_path, "030618", [A, B])
    gates = tmp_path / "benchmarks" / "results" / "gates" / "033645"
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "pytest.json").write_text(json.dumps({"passed": 1}), encoding="utf-8")
    write_record(tmp_path, "041008", [A])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "041008" in bad[0]


def test_a_record_whose_files_is_text_is_not_judged(tmp_path: Path) -> None:
    write_record(tmp_path, "030618", [A, B])
    write_record(tmp_path, "033645", "tests/test_alpha.py")
    assert arm(tmp_path) == []


def test_a_non_text_entry_is_ignored_on_both_sides(tmp_path: Path) -> None:
    write_record(tmp_path, "030618", [A, 7, None])
    write_record(tmp_path, "033645", [A])
    assert arm(tmp_path) == []


def test_a_blank_entry_is_ignored_on_both_sides(tmp_path: Path) -> None:
    write_record(tmp_path, "030618", [A, "", "   "])
    write_record(tmp_path, "033645", [A])
    assert arm(tmp_path) == []


def test_entries_are_compared_after_stripping(tmp_path: Path) -> None:
    write_record(tmp_path, "030618", [A, "  " + B + "  "])
    write_record(tmp_path, "033645", [A, B])
    assert arm(tmp_path) == []


def test_a_record_kept_as_prose_is_not_judged(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "030618"
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "pytest.json").write_text("files: tests/test_alpha.py", encoding="utf-8")
    write_record(tmp_path, "033645", [A])
    assert arm(tmp_path) == []


def test_no_gate_directory_at_all_is_not_a_finding(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_real_archive_reports_nothing() -> None:
    bad = arm(ROOT)
    assert bad == [], bad


def test_the_arm_is_wired_into_the_report() -> None:
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert source.count(
        "bad_no_module_leaves_the_slice_between_rounds = _no_module_leaves_the_slice_between_rounds_unbound(root)"
    ) == 1
    assert "_no_module_leaves_the_slice_between_rounds," in source

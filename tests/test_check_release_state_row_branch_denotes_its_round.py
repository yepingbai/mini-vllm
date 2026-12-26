"""Tests for the row-branch-denotes-its-round arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _row_branch_denotes_its_round_unbound as arm  # noqa: E402


def _row(root: Path, run: str, branch) -> None:
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(json.dumps({"branch": branch}), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_row_whose_branch_names_its_run_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "185840", "bench-dev-improved-185840-agent1")
    assert arm(tmp_path) == []


def test_the_retry_spelling_still_denotes_the_run(tmp_path: Path) -> None:
    _row(tmp_path, "143001-r2", "bench-dev-improved-143001-agent1-r2")
    assert arm(tmp_path) == []


def test_the_destination_an_early_round_recorded_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "052241", "prerelease")
    assert arm(tmp_path) == []


def test_a_branch_of_another_round_is_one_finding(tmp_path: Path) -> None:
    _row(tmp_path, "185840", "bench-dev-improved-100430-agent1")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "185840" in bad[0] and "100430" in bad[0] and "another round" in bad[0]


def test_a_branch_that_is_not_a_string_is_refused(tmp_path: Path) -> None:
    _row(tmp_path, "185840", 7)
    bad = arm(tmp_path)
    assert len(bad) == 1 and "not a branch name" in bad[0]


def test_a_row_with_no_branch_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "185840", None)
    assert arm(tmp_path) == []


def test_a_blank_branch_is_not_a_claim(tmp_path: Path) -> None:
    _row(tmp_path, "185840", "   ")
    assert arm(tmp_path) == []


def test_the_grandfathered_rows_are_not_read(tmp_path: Path) -> None:
    for run in ("102101", "160133", "162206", "163340"):
        _row(tmp_path, run, "bench-dev-improved-153703-agent1")
    assert arm(tmp_path) == []


def test_a_list_shaped_row_is_refused_by_the_reader(tmp_path: Path) -> None:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "185840.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_json_row_is_skipped(tmp_path: Path) -> None:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "185840.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_finding_beside_clean_rows_is_one(tmp_path: Path) -> None:
    _row(tmp_path, "185840", "bench-dev-improved-185840-agent1")
    _row(tmp_path, "185900", "bench-dev-improved-175904-agent1")
    _row(tmp_path, "185901", "prerelease")
    assert len(arm(tmp_path)) == 1


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_row_branch_denotes_its_round_unbound(root)" in text
    assert "bad_row_branch_denotes_its_round" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a row's branch denotes no commit of its round" in text


def test_the_grandfather_set_is_the_measured_drift() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert 'ROW_BRANCH_GRANDFATHERED = frozenset({"102101", "160133", "162206", "163340"})' in text

"""Tests for the row proposal-record arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _row_proposal_record_is_the_filing_of_its_own_round_unbound as arm,
)


def _row(root: Path, run: str, payload) -> None:
    folder = root / "benchmarks" / "ledger"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{run}.json").write_text(json.dumps(payload), encoding="utf-8")


def _file(root: Path, run: str, name: str = "proposals.json") -> str:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text("{}", encoding="utf-8")
    return f"benchmarks/results/gates/{run}/{name}"


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_ledger_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_row_without_proposals_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "140439", {"decision": "rejected"})
    assert arm(tmp_path) == []


def test_a_proposals_that_is_not_a_mapping_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "140439", {"proposals": ["140439-p1"]})
    assert arm(tmp_path) == []


def test_a_row_without_a_record_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "140439", {"proposals": {"approved": "140439-p1"}})
    assert arm(tmp_path) == []


def test_a_blank_record_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "140439", {"proposals": {"record": "  "}})
    assert arm(tmp_path) == []


def test_a_record_that_is_not_a_string_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "140439", {"proposals": {"record": 7}})
    assert arm(tmp_path) == []


def test_a_row_naming_its_own_filing_is_silent(tmp_path: Path) -> None:
    name = _file(tmp_path, "140439")
    _row(tmp_path, "140439", {"proposals": {"record": name}})
    assert arm(tmp_path) == []


def test_a_record_under_the_tooling_copy_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / ".orchestrator" / "proposals" / "140439"
    folder.mkdir(parents=True)
    (folder / "proposals.json").write_text("{}", encoding="utf-8")
    _row(tmp_path, "140439",
         {"proposals": {"record": ".orchestrator/proposals/140439/proposals.json"}})
    assert arm(tmp_path) == []


def test_a_missing_record_is_one_finding(tmp_path: Path) -> None:
    _row(tmp_path, "140439",
         {"proposals": {"record": "benchmarks/results/gates/140439/proposals.json"}})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "does not exist" in bad[0]


def test_another_rounds_filing_is_one_finding(tmp_path: Path) -> None:
    name = _file(tmp_path, "133017")
    _row(tmp_path, "140439", {"proposals": {"record": name}})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "133017" in bad[0]


def test_one_broken_row_beside_agreeing_rows_is_one_finding(tmp_path: Path) -> None:
    _row(tmp_path, "140439", {"proposals": {"record": _file(tmp_path, "140439")}})
    _row(tmp_path, "141000", {"proposals": {"record": _file(tmp_path, "133017")}})
    _row(tmp_path, "141500", {"proposals": {"record": _file(tmp_path, "141500")}})
    assert len(arm(tmp_path)) == 1


def test_a_list_shaped_ledger_file_is_refused_by_the_reader(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "ledger"
    folder.mkdir(parents=True)
    (folder / "140439.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_row_proposal_record_is_the_filing_of_its_own_round_unbound(root)" in text
    assert "bad_row_proposal_record_is_the_filing_of_its_own_round" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a row's proposal record is not the filing of its own round" in text

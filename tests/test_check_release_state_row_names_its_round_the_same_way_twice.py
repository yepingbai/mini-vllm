"""Tests for the row run_id/cycle agreement arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _row_names_its_round_the_same_way_twice_unbound as arm  # noqa: E402


def _row(root: Path, run: str, payload) -> None:
    folder = root / "benchmarks" / "ledger"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{run}.json").write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_pair_that_agrees_is_silent(tmp_path: Path) -> None:
    _row(tmp_path, "172419", {"run_id": "172419", "cycle": "172419"})
    assert arm(tmp_path) == []


def test_a_row_with_only_a_run_id_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "172419", {"run_id": "172419"})
    assert arm(tmp_path) == []


def test_a_row_with_only_a_cycle_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "172419", {"cycle": "172419"})
    assert arm(tmp_path) == []


def test_a_blank_cycle_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "172419", {"run_id": "172419", "cycle": "  "})
    assert arm(tmp_path) == []


def test_a_cycle_that_is_not_a_string_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "172419", {"run_id": "172419", "cycle": 172419})
    assert arm(tmp_path) == []


def test_a_run_id_that_is_not_a_string_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "172419", {"run_id": None, "cycle": "172419"})
    assert arm(tmp_path) == []


def test_a_pair_that_disagrees_is_one_finding(tmp_path: Path) -> None:
    _row(tmp_path, "172419", {"run_id": "172419", "cycle": "172500"})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "two rounds to two readers" in bad[0] and "172419" in bad[0]


def test_a_padded_pair_is_read_as_stated(tmp_path: Path) -> None:
    _row(tmp_path, "172419", {"run_id": " 172419 ", "cycle": "172419"})
    assert arm(tmp_path) == []


def test_a_suffix_round_is_read_as_stated(tmp_path: Path) -> None:
    _row(tmp_path, "172419-r2", {"run_id": "172419-r2", "cycle": "172419-r2"})
    assert arm(tmp_path) == []


def test_one_finding_beside_two_agreeing_rows_is_one(tmp_path: Path) -> None:
    _row(tmp_path, "172419", {"run_id": "172419", "cycle": "172419"})
    _row(tmp_path, "172500", {"run_id": "172500", "cycle": "172510"})
    _row(tmp_path, "172600", {"run_id": "172600", "cycle": "172600"})
    assert len(arm(tmp_path)) == 1


def test_a_list_shaped_row_is_refused_by_the_reader(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "ledger"
    folder.mkdir(parents=True)
    (folder / "172419.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_row_names_its_round_the_same_way_twice_unbound(root)" in text
    assert "bad_row_names_its_round_the_same_way_twice" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a ledger row names two different rounds" in text

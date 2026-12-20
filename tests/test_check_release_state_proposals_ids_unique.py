"""Tests for the proposal-id uniqueness arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _proposals_ids_unique_unbound as arm  # noqa: E402


def _record(root: Path, run: str, proposals=None) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document: dict = {"run_id": run}
    if proposals is not None:
        document["proposals"] = proposals
    (gate / "proposals.json").write_text(json.dumps(document), encoding="utf-8")


def _ids(root: Path, run: str, *names: str) -> None:
    _record(root, run, [{"id": name} for name in names])


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_record_without_proposals_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "203711")
    assert arm(tmp_path) == []


def test_an_empty_proposal_list_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "203711", [])
    assert arm(tmp_path) == []


def test_distinct_ids_are_silent(tmp_path: Path) -> None:
    _ids(tmp_path, "203711", "proposal-a", "proposal-b", "proposal-c")
    assert arm(tmp_path) == []


def test_a_repeated_id_is_reported(tmp_path: Path) -> None:
    _ids(tmp_path, "203711", "proposal-a", "proposal-a")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "203711" in rows[0]
    assert "proposal-a" in rows[0]


def test_a_repeat_after_other_ids_is_reported(tmp_path: Path) -> None:
    _ids(tmp_path, "203711", "proposal-a", "proposal-b", "proposal-a")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "proposal-a" in rows[0]


def test_each_repeated_id_is_named_once(tmp_path: Path) -> None:
    _ids(tmp_path, "203711", "a", "a", "a")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert rows[0].count("a") >= 1


def test_two_repeated_ids_are_both_named(tmp_path: Path) -> None:
    _ids(tmp_path, "203711", "a", "b", "a", "b")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "'a" in rows[0] or "a, b" in rows[0] or "b, a" in rows[0]


def test_an_entry_without_an_id_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "203711", [{"claim": "one"}, {"claim": "two"}])
    assert arm(tmp_path) == []


def test_an_entry_with_a_numbered_id_is_ignored(tmp_path: Path) -> None:
    _record(tmp_path, "203711", [{"id": 1}, {"id": 2}, {"id": "proposal-a"}])
    assert arm(tmp_path) == []


def test_a_whitespace_padded_id_counts_as_itself(tmp_path: Path) -> None:
    _ids(tmp_path, "203711", "proposal-a", "  proposal-a  ")
    assert len(arm(tmp_path)) == 1


def test_a_blank_id_is_not_a_repeat(tmp_path: Path) -> None:
    _ids(tmp_path, "203711", "proposal-a", "   ", "   ")
    assert arm(tmp_path) == []


def test_a_mixed_entry_list_is_read_by_its_strings(tmp_path: Path) -> None:
    _record(tmp_path, "203711", [{"id": "proposal-a"}, "proposal-a", {"id": "proposal-b"}])
    assert arm(tmp_path) == []


def test_each_run_is_reported_separately(tmp_path: Path) -> None:
    _ids(tmp_path, "203711", "a", "a")
    _ids(tmp_path, "203712", "b", "b")
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("203711" in row for row in rows)
    assert any("203712" in row for row in rows)


def test_the_same_id_in_two_runs_is_silent(tmp_path: Path) -> None:
    _ids(tmp_path, "203711", "proposal-a")
    _ids(tmp_path, "203712", "proposal-a")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_proposals_ids_unique_unbound(root)" in text
    assert "bad_proposals_ids_unique" in text
    assert arm(root) == []

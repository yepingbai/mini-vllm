"""Tests for the publish-stamp full-id arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _published_stamp_ids_full_unbound as arm  # noqa: E402

FULL = "a" * 40


def _record(root: Path, run: str, published=None) -> None:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document: dict = {"run_id": run}
    if published is not None:
        document["published"] = published
    (gate / "pytest.json").write_text(json.dumps(document), encoding="utf-8")


def _stamp(**fields) -> dict:
    return dict(fields)


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_record_without_a_stamp_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "205053")
    assert arm(tmp_path) == []


def test_a_stamp_without_ids_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "205053", _stamp(contract="run-tree-sha/1"))
    assert arm(tmp_path) == []


def test_full_ids_are_silent(tmp_path: Path) -> None:
    _record(tmp_path, "205053", _stamp(final_head=FULL, final_tree="b" * 40))
    assert arm(tmp_path) == []


def test_an_abbreviated_head_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "205053", _stamp(final_head="f33758b"))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "205053" in rows[0]
    assert "f33758b" in rows[0]


def test_an_abbreviated_tree_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "205053", _stamp(final_tree="390ac06"))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "final_tree" in rows[0]


def test_both_abbreviated_are_reported_separately(tmp_path: Path) -> None:
    _record(tmp_path, "205053", _stamp(final_head="abc1234", final_tree="def5678"))
    assert len(arm(tmp_path)) == 2


def test_an_uppercase_id_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "205053", _stamp(final_head="A" * 40))
    assert len(arm(tmp_path)) == 1


def test_a_ninety_nine_character_id_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "205053", _stamp(final_head="a" * 39))
    assert len(arm(tmp_path)) == 1


def test_a_symbolic_ref_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "205053", _stamp(final_head="HEAD"))
    assert len(arm(tmp_path)) == 1


def test_a_null_id_is_reported(tmp_path: Path) -> None:
    _record(tmp_path, "205053", _stamp(final_head=None))
    assert len(arm(tmp_path)) == 1


def test_a_missing_tree_is_silent_when_the_head_is_full(tmp_path: Path) -> None:
    _record(tmp_path, "205053", _stamp(final_head=FULL))
    assert arm(tmp_path) == []


def test_a_stamp_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _record(tmp_path, "205053", "published")
    assert arm(tmp_path) == []


def test_a_gate_document_is_silent(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "205053"
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "gate.json").write_text(
        json.dumps({"published": {"final_head": "abc1234"}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_each_run_is_reported_separately(tmp_path: Path) -> None:
    _record(tmp_path, "205053", _stamp(final_head="abc1234"))
    _record(tmp_path, "205054", _stamp(final_tree="def5678"))
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("205053" in row for row in rows)
    assert any("205054" in row for row in rows)


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_published_stamp_ids_full_unbound(root)" in text
    assert "bad_published_stamp_ids_full" in text
    assert arm(root) == []

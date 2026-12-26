"""Tests for the publish-stamp contract/refs arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _publish_stamps_declare_their_contract_and_refs_unbound as arm,
)


def _write(root: Path, stamp, run="032253") -> None:
    d = root / "benchmarks" / "results" / "gates" / run
    d.mkdir(parents=True, exist_ok=True)
    (d / "pytest.json").write_text(json.dumps({"run_id": run, "published": stamp}),
                                   encoding="utf-8")


def _stamp(contract="run-tree-sha/1", refs=None):
    if refs is None:
        refs = ["refs/heads/bench-dev-improved-032253-agent1"]
    return {"final_head": "a" * 40, "final_tree": "b" * 40,
            "refs_containing": refs, "contract": contract}


def test_no_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_well_formed_stamp_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _stamp())
    assert arm(tmp_path) == []


def test_a_stamp_without_a_published_block_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "gates" / "032253"
    d.mkdir(parents=True, exist_ok=True)
    (d / "pytest.json").write_text(json.dumps({"run_id": "032253"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_legacy_stamp_without_the_fields_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, {"final_head": "a" * 40, "final_tree": "b" * 40})
    assert arm(tmp_path) == []


def test_an_unknown_contract_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _stamp(contract="run-tree-sha/9"))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "run-tree-sha/9" in rows[0]


def test_an_empty_refs_list_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _stamp(refs=[]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "no ref" in rows[0]


def test_a_short_ref_name_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _stamp(refs=["bench-dev-improved-032253-agent1"]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "full refs/... name" in rows[0]


def test_a_refs_value_that_is_not_a_list_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _stamp(refs="refs/heads/x"))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "no ref" in rows[0]


def test_several_refs_are_all_checked(tmp_path: Path) -> None:
    _write(tmp_path, _stamp(refs=["refs/heads/ok", "bad"]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "'bad'" in rows[0]


def test_every_gate_directory_is_visited(tmp_path: Path) -> None:
    _write(tmp_path, _stamp(), run="010000")
    _write(tmp_path, _stamp(contract="other/1"), run="020000")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "020000" in rows[0]


def test_an_unreadable_stamp_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "gates" / "032253"
    d.mkdir(parents=True, exist_ok=True)
    (d / "pytest.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_dict_document_is_out_of_scope(tmp_path: Path) -> None:
    d = tmp_path / "benchmarks" / "results" / "gates" / "032253"
    d.mkdir(parents=True, exist_ok=True)
    (d / "pytest.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_contract_of_another_type_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, _stamp(contract=None))
    assert arm(tmp_path) == []


def test_a_refs_entry_of_another_type_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _stamp(refs=[7]))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "refs/... name" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_publish_stamps_declare_their_contract_and_refs_unbound(root)" in text
    assert "bad_publish_stamps_declare_their_contract_and_refs" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a publish stamp does not declare a contract a reader implements or a full ref" in text

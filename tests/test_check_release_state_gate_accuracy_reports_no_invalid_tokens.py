"""Tests for the accuracy-reports-no-invalid-tokens arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_accuracy_reports_no_invalid_tokens_unbound as arm,
)


def _write(root: Path, block: object, name: str = "015214", sidecar: bool = False) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    if sidecar:
        (folder / "accuracy.json").write_text(json.dumps(block), encoding="utf-8")
        return
    (folder / "comparison.json").write_text(
        json.dumps({"accuracy": block}), encoding="utf-8"
    )


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_empty_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"invalid_token_ids": []})
    assert arm(tmp_path) == []


def test_an_invalid_id_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, {"invalid_token_ids": [151936]})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "invalid token id(s)" in bad[0]
    assert "151936" in bad[0]


def test_many_ids_are_summarized(tmp_path: Path) -> None:
    _write(tmp_path, {"invalid_token_ids": [1, 2, 3, 4, 5]})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert ", ..." in bad[0]


def test_a_sidecar_is_read(tmp_path: Path) -> None:
    _write(tmp_path, {"invalid_token_ids": [7]}, sidecar=True)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "accuracy.json" in bad[0]


def test_both_copies_are_read(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "015214"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"accuracy": {"invalid_token_ids": [1]}}), encoding="utf-8"
    )
    (folder / "accuracy.json").write_text(
        json.dumps({"invalid_token_ids": [2]}), encoding="utf-8"
    )
    assert len(arm(tmp_path)) == 2


def test_a_block_without_the_field_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"total": 12})
    assert arm(tmp_path) == []


def test_a_field_that_is_not_a_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"invalid_token_ids": 0})
    assert arm(tmp_path) == []


def test_a_null_field_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"invalid_token_ids": None})
    assert arm(tmp_path) == []


def test_an_accuracy_block_that_is_not_a_mapping_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [1, 2])
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "015214"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_sidecar_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "015214"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(json.dumps({"accuracy": {"invalid_token_ids": []}}), encoding="utf-8")
    (folder / "accuracy.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_accuracy_reports_no_invalid_tokens_unbound(root)" in text
    assert "bad_gate_accuracy_reports_no_invalid_tokens" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "an accuracy block lists token ids outside the vocabulary it certifies" in text

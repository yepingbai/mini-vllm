"""Tests for the one-checkpoint arm: every row files the archive's digest."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._every_archived_row_files_the_same_weights_unbound

DIGEST = "f47f7117" + "0" * 56
OTHER = "a" * 64


def write_row(root: Path, run_id: str, model: object) -> None:
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run_id}.json").write_text(json.dumps({"run_id": run_id, "model": model}), encoding="utf-8")


def test_one_digest_across_rows_is_silent(tmp_path: Path) -> None:
    write_row(tmp_path, "092052", {"path": "Qwen3-0.6B", "sha256": DIGEST})
    write_row(tmp_path, "095133", {"path": "Qwen3-0.6B", "sha256": DIGEST})
    assert arm(tmp_path) == []


def test_a_second_digest_is_reported(tmp_path: Path) -> None:
    write_row(tmp_path, "092052", {"path": "Qwen3-0.6B", "sha256": DIGEST})
    write_row(tmp_path, "095133", {"path": "Qwen3-0.6B", "sha256": OTHER})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "095133" in bad[0]
    assert OTHER in bad[0]
    assert DIGEST in bad[0]


def test_the_first_row_sets_the_expectation(tmp_path: Path) -> None:
    write_row(tmp_path, "060945", {"sha256": OTHER})
    write_row(tmp_path, "092052", {"sha256": DIGEST})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "092052" in bad[0]


def test_two_strangers_are_both_reported(tmp_path: Path) -> None:
    write_row(tmp_path, "092052", {"sha256": DIGEST})
    write_row(tmp_path, "080336", {"sha256": OTHER})
    write_row(tmp_path, "084025", {"sha256": "b" * 64})
    assert len(arm(tmp_path)) == 2


def test_a_row_without_a_model_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "092052", None)
    write_row(tmp_path, "095133", {"sha256": DIGEST})
    assert arm(tmp_path) == []


def test_a_missing_model_key_is_skipped(tmp_path: Path) -> None:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "092052.json").write_text(json.dumps({"run_id": "092052"}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_object_model_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "092052", "Qwen3-0.6B")
    assert arm(tmp_path) == []


def test_a_null_digest_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "092052", {"sha256": None})
    write_row(tmp_path, "095133", {"sha256": DIGEST})
    assert arm(tmp_path) == []


def test_a_missing_digest_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "092052", {"path": "Qwen3-0.6B"})
    assert arm(tmp_path) == []


def test_a_blank_digest_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "092052", {"sha256": "   "})
    write_row(tmp_path, "095133", {"sha256": DIGEST})
    assert arm(tmp_path) == []


def test_a_non_string_digest_is_skipped(tmp_path: Path) -> None:
    write_row(tmp_path, "092052", {"sha256": 47})
    assert arm(tmp_path) == []


def test_a_padded_digest_is_read_trimmed(tmp_path: Path) -> None:
    write_row(tmp_path, "092052", {"sha256": DIGEST})
    write_row(tmp_path, "095133", {"sha256": f"  {DIGEST}  "})
    assert arm(tmp_path) == []


def test_the_digest_is_read_case_sensitively(tmp_path: Path) -> None:
    write_row(tmp_path, "092052", {"sha256": DIGEST})
    write_row(tmp_path, "095133", {"sha256": DIGEST.upper()})
    assert len(arm(tmp_path)) == 1


def test_a_non_object_row_is_skipped(tmp_path: Path) -> None:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "092052.json").write_text("[1]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_ledger_tree_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_files_outside_the_six_digit_shape_are_ignored(tmp_path: Path) -> None:
    write_row(tmp_path, "092052", {"sha256": DIGEST})
    ledger = tmp_path / "benchmarks" / "ledger"
    (ledger / "notes.json").write_text(json.dumps({"model": {"sha256": OTHER}}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_path_is_not_judged(tmp_path: Path) -> None:
    write_row(tmp_path, "092052", {"path": "/data/models/Qwen3-0.6B", "sha256": DIGEST})
    write_row(tmp_path, "095133", {"path": "Qwen3-0.6B", "sha256": DIGEST})
    assert arm(tmp_path) == []


def test_the_arm_is_wired_into_the_report(tmp_path: Path) -> None:
    source = (ROOT / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    wire = "    bad_every_archived_row_files_the_same_weights = _every_archived_row_files_the_same_weights_unbound(root)\n"
    assert source.count(wire) == 1
    assert (
        "not bad_every_archived_row_files_the_same_weights, "
        '"a ledger row files a checkpoint digest the archive'
    ) in source

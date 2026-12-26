"""Tests for the row base_sha is the base its verdict names arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _row_base_sha_is_the_base_its_verdict_names_unbound as arm  # noqa: E402

LONG = "0123456789abcdef0123456789abcdef01234567"


def _row(root: Path, run: str, base=None) -> None:
    folder = root / "benchmarks" / "ledger"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{run}.json").write_text(json.dumps({"run_id": run, "base_sha": base}),
                                       encoding="utf-8")


def _verdict(root: Path, run: str, base=None, name: str = "no_gate.json") -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps({"base_sha": base}), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_ledger_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results" / "gates").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_row_without_a_base_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "084630")
    _verdict(tmp_path, "084630", LONG)
    assert arm(tmp_path) == []


def test_a_base_that_is_not_a_string_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "084630", ["x"])
    _verdict(tmp_path, "084630", LONG)
    assert arm(tmp_path) == []


def test_a_blank_row_base_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "084630", "   ")
    _verdict(tmp_path, "084630", LONG)
    assert arm(tmp_path) == []


def test_a_row_with_no_verdict_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "084630", LONG)
    assert arm(tmp_path) == []


def test_a_verdict_without_a_base_is_ignored(tmp_path: Path) -> None:
    _row(tmp_path, "084630", LONG)
    _verdict(tmp_path, "084630")
    assert arm(tmp_path) == []


def test_identical_bases_are_silent(tmp_path: Path) -> None:
    _row(tmp_path, "084630", LONG)
    _verdict(tmp_path, "084630", LONG)
    assert arm(tmp_path) == []


def test_a_short_verdict_base_is_a_prefix_of_the_row_base(tmp_path: Path) -> None:
    _row(tmp_path, "084630", LONG)
    _verdict(tmp_path, "084630", LONG[:12])
    assert arm(tmp_path) == []


def test_a_short_row_base_is_a_prefix_of_the_verdict_base(tmp_path: Path) -> None:
    _row(tmp_path, "084630", LONG[:8])
    _verdict(tmp_path, "084630", LONG)
    assert arm(tmp_path) == []


def test_a_gate_verdict_is_read_too(tmp_path: Path) -> None:
    _row(tmp_path, "084630", LONG)
    _verdict(tmp_path, "084630", "fedcba9876543210fedcba9876543210fedcba98", "gate.json")
    assert len(arm(tmp_path)) == 1


def test_a_contradicted_base_is_reported(tmp_path: Path) -> None:
    _row(tmp_path, "084630", LONG)
    _verdict(tmp_path, "084630", "fedcba9876543210fedcba9876543210fedcba98")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "084630" in bad[0] and "no_gate.json" in bad[0]


def test_the_report_quotes_both_bases(tmp_path: Path) -> None:
    _row(tmp_path, "084630", LONG)
    _verdict(tmp_path, "084630", "fedcba9876543210")
    finding = arm(tmp_path)[0]
    assert LONG in finding and "fedcba9876543210" in finding


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_row_base_sha_is_the_base_its_verdict_names_unbound(root)" in text
    assert "bad_row_base_sha_is_the_base_its_verdict_names" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a row's base_sha is not the base its verdict names" in text

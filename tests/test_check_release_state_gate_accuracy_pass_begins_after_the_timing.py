"""Tests for the accuracy-pass-begins-after-the-timing arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_accuracy_pass_begins_after_the_timing_it_judges_unbound as arm,
)

CREATED = "2026-12-03T00:11:23+0800"


def _write(root: Path, created: object, started: object, name: str = "030731") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comparison.json").write_text(
        json.dumps({"created_at": created, "accuracy": {"started_at": started}}),
        encoding="utf-8",
    )


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_archive_shape_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, CREATED, "2026-12-03T00:14:49+0800")
    assert arm(tmp_path) == []


def test_a_later_start_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, CREATED, "2026-12-03T01:00:00+0800")
    assert arm(tmp_path) == []


def test_the_same_moment_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, CREATED, CREATED)
    assert arm(tmp_path) == []


def test_one_second_of_slack_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "2026-12-03T00:11:24+0800", CREATED)
    assert arm(tmp_path) == []


def test_a_start_before_the_record_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, CREATED, "2026-12-03T00:08:00+0800")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "began scoring at" in bad[0]
    assert "overlapped the rounds it judged" in bad[0]


def test_a_start_well_before_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, CREATED, "2026-12-02T23:00:00+0800")
    assert len(arm(tmp_path)) == 1


def test_a_missing_start_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, CREATED, None)
    assert arm(tmp_path) == []


def test_a_missing_created_at_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, None, "2026-12-03T00:14:49+0800")
    assert arm(tmp_path) == []


def test_an_unparseable_start_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, CREATED, "yesterday")
    assert arm(tmp_path) == []


def test_an_unparseable_created_at_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "soon", "2026-12-03T00:14:49+0800")
    assert arm(tmp_path) == []


def test_a_numeric_start_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, CREATED, 1764000000)
    assert arm(tmp_path) == []


def test_an_accuracy_block_that_is_not_a_mapping_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "030731"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"created_at": CREATED, "accuracy": [1, 2]}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_gate_without_accuracy_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "030731"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text(
        json.dumps({"created_at": CREATED}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "030731"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_overlapping_gate_among_good_ones_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, CREATED, "2026-12-03T00:14:49+0800", name="030731")
    _write(tmp_path, "2026-12-03T00:20:00+0800", CREATED, name="030732")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "gates/030732/comparison.json" in bad[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_accuracy_pass_begins_after_the_timing_it_judges_unbound(root)" in text
    assert "bad_gate_accuracy_pass_begins_after_the_timing_it_judges" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate's accuracy pass began before the timing it judges" in text

"""Tests for the gate-samples-meet-the-floor arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_samples_meet_the_floor_config_declares_unbound as arm,
)


def _write(root: Path, doc: object, name: str = "010203") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comparison.json").write_text(json.dumps(doc), encoding="utf-8")


def _gate(floor: object = 2, samples: object = 2) -> dict:
    return {
        "config": {"min_samples": floor},
        "metrics": {"decode_b8": {"baseline": {"samples": samples}}},
    }


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_series_at_the_floor_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _gate(samples=2))
    assert arm(tmp_path) == []


def test_a_series_above_the_floor_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _gate(samples=5))
    assert arm(tmp_path) == []


def test_a_single_sample_under_a_floor_of_two_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _gate(samples=1))
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "min_samples=2" in bad[0]
    assert "archives 1 sample(s)" in bad[0]


def test_a_floor_of_three_reports_two(tmp_path: Path) -> None:
    _write(tmp_path, _gate(floor=3, samples=2))
    assert len(arm(tmp_path)) == 1


def test_both_sides_are_read(tmp_path: Path) -> None:
    doc = {
        "config": {"min_samples": 2},
        "metrics": {
            "decode_b8": {
                "baseline": {"samples": 2},
                "candidate": {"samples": 1},
            }
        },
    }
    _write(tmp_path, doc)
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "candidate" in bad[0]


def test_every_case_is_read(tmp_path: Path) -> None:
    doc = {
        "config": {"min_samples": 2},
        "metrics": {
            "decode_b8": {"baseline": {"samples": 1}},
            "prefill_512": {"candidate": {"samples": 1}},
        },
    }
    _write(tmp_path, doc)
    assert len(arm(tmp_path)) == 2


def test_a_config_without_a_floor_is_silent(tmp_path: Path) -> None:
    doc = {"config": {}, "metrics": {"decode_b8": {"baseline": {"samples": 1}}}}
    _write(tmp_path, doc)
    assert arm(tmp_path) == []


def test_a_null_floor_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _gate(floor=None, samples=1))
    assert arm(tmp_path) == []


def test_a_floor_that_is_not_a_number_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _gate(floor="two", samples=1))
    assert arm(tmp_path) == []


def test_a_boolean_floor_is_not_a_number(tmp_path: Path) -> None:
    _write(tmp_path, _gate(floor=True, samples=0))
    assert arm(tmp_path) == []


def test_a_floor_below_one_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _gate(floor=0, samples=0))
    assert arm(tmp_path) == []


def test_a_side_without_a_count_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _gate(samples=None))
    assert arm(tmp_path) == []


def test_a_boolean_count_is_not_a_count(tmp_path: Path) -> None:
    _write(tmp_path, _gate(samples=True))
    assert arm(tmp_path) == []


def test_a_missing_config_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"metrics": {"decode_b8": {"baseline": {"samples": 1}}}})
    assert arm(tmp_path) == []


def test_a_config_that_is_not_a_mapping_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"config": [2], "metrics": {"decode_b8": {"baseline": {"samples": 1}}}})
    assert arm(tmp_path) == []


def test_an_unreadable_record_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "010203"
    folder.mkdir(parents=True)
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_samples_meet_the_floor_config_declares_unbound(root)" in text
    assert "bad_gate_samples_meet_the_floor_config_declares" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate archives fewer samples than the floor its own config declares" in text

"""Tests for the interval-exists-exactly-when-it-has-one arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _raw_sample_interval_is_recorded_exactly_when_it_has_one_unbound as arm,
)

_MULTI = {"out_tokens": 40, "itl_p50_ms": 23.7}
_SINGLE = {"out_tokens": 1}


def _multi(**changes: object) -> dict:
    sample = dict(_MULTI)
    sample.update(changes)
    return sample


def _single(**changes: object) -> dict:
    sample = dict(_SINGLE)
    sample.update(changes)
    return sample


def _write(
    root: Path,
    samples: object = None,
    name: str = "010101",
    case: str = "decode_b8",
    side: str = "baseline",
) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "raw.json").write_text(
        json.dumps({side: {case: [_multi(), _single()] if samples is None else samples}}),
        encoding="utf-8",
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_archive_shape_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_two_tokens_with_an_interval_are_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_multi(out_tokens=2)])
    assert arm(tmp_path) == []


def test_zero_tokens_without_an_interval_are_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_single(out_tokens=0)])
    assert arm(tmp_path) == []


def test_many_tokens_without_an_interval_are_reported(tmp_path: Path) -> None:
    _write(tmp_path, [{"out_tokens": 40}])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/010101/raw.json" in rows[0]
    assert "baseline.decode_b8[0]" in rows[0]
    assert "it produced 40 tokens but files no itl_p50_ms" in rows[0]


def test_a_single_token_with_an_interval_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_single(itl_p50_ms=23.7)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "it produced 1 token(s) but files itl_p50_ms=23.7" in rows[0]


def test_a_zero_token_sample_with_an_interval_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [{"out_tokens": 0, "itl_p50_ms": 1.0}])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "it produced 0 token(s)" in rows[0]


def test_every_offending_sample_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [{"out_tokens": 9}, _single(itl_p50_ms=2.0)])
    assert len(arm(tmp_path)) == 2


def test_every_side_and_case_is_read(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "020202"
    folder.mkdir(parents=True)
    (folder / "raw.json").write_text(
        json.dumps(
            {
                "baseline": {"decode_b1": [{"out_tokens": 5}]},
                "candidate": {"prefill_512": [_single(itl_p50_ms=0.4)]},
            }
        ),
        encoding="utf-8",
    )
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert any("baseline.decode_b1" in row for row in rows)
    assert any("candidate.prefill_512" in row for row in rows)


def test_a_missing_token_count_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [{"itl_p50_ms": 1.0}])
    assert arm(tmp_path) == []


def test_a_token_count_that_is_not_an_integer_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [{"out_tokens": "40"}])
    assert arm(tmp_path) == []


def test_a_boolean_token_count_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [{"out_tokens": True}])
    assert arm(tmp_path) == []


def test_an_interval_that_is_text_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [{"out_tokens": 1, "itl_p50_ms": "fast"}])
    assert arm(tmp_path) == []


def test_an_interval_that_is_null_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [{"out_tokens": 1, "itl_p50_ms": None}])
    assert arm(tmp_path) == []


def test_a_boolean_interval_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [{"out_tokens": 1, "itl_p50_ms": True}])
    assert arm(tmp_path) == []


def test_a_sample_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, ["nope"])
    assert arm(tmp_path) == []


def test_a_case_that_is_not_a_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"samples": []})
    assert arm(tmp_path) == []


def test_a_side_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "030303"
    folder.mkdir(parents=True)
    (folder / "raw.json").write_text(json.dumps({"baseline": [1]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_record_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "040404"
    folder.mkdir(parents=True)
    (folder / "raw.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_raw_sample_interval_is_recorded_exactly_when_it_has_one_unbound(root)" in text
    assert "bad_raw_sample_interval_is_recorded_exactly_when_it_has_one" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "per-token interval it cannot have measured" in text

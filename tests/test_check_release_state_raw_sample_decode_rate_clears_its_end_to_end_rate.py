"""Tests for the raw-sample decode-rate-vs-end-to-end-rate arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _raw_sample_decode_rate_clears_its_end_to_end_rate_unbound as arm,
)

_RATES = {"out_tok_s": 60.0, "decode_tok_s": 72.0}


def _sample(**changes: object) -> dict:
    sample = dict(_RATES)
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
        json.dumps({side: {case: [_sample()] if samples is None else samples}}),
        encoding="utf-8",
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_decode_rate_above_the_whole_rate_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_an_equal_pair_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(decode_tok_s=60.0)])
    assert arm(tmp_path) == []


def test_a_decode_rate_below_the_whole_rate_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(decode_tok_s=41.5)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101" in rows[0]
    assert "baseline.decode_b8[0]" in rows[0]
    assert "decode_tok_s=41.5 below its own out_tok_s=60.0" in rows[0]


def test_each_sample_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(), _sample(decode_tok_s=59.0)])
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "[1]" in rows[0]


def test_each_side_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path)
    _write(tmp_path, [_sample(decode_tok_s=12.0)], side="candidate")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "candidate" in rows[0]


def test_each_gate_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path)
    _write(tmp_path, [_sample(decode_tok_s=12.0)], name="020202")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "020202" in rows[0]


def test_a_sample_without_the_decode_rate_is_silent(tmp_path: Path) -> None:
    sample = _sample()
    del sample["decode_tok_s"]
    _write(tmp_path, [sample])
    assert arm(tmp_path) == []


def test_a_sample_without_the_whole_rate_is_silent(tmp_path: Path) -> None:
    sample = _sample()
    del sample["out_tok_s"]
    _write(tmp_path, [sample])
    assert arm(tmp_path) == []


def test_a_decode_rate_that_is_not_a_number_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(decode_tok_s="72")])
    assert arm(tmp_path) == []


def test_a_boolean_rate_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_sample(out_tok_s=True)])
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


def test_a_record_that_is_not_json_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "050505"
    folder.mkdir(parents=True)
    (folder / "raw.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_raw_sample_decode_rate_clears_its_end_to_end_rate_unbound(root)" in text
    assert "bad_raw_sample_decode_rate_clears_its_end_to_end_rate" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "decode rate is below its end-to-end rate" in text

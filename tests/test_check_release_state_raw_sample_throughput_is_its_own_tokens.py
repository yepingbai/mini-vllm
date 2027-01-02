"""Tests for the raw-sample arithmetic arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _raw_sample_throughput_is_its_own_tokens_over_wall_unbound as arm,
)

_SAMPLE = {
    "out_tokens": 128,
    "wall_s": 4.0,
    "out_tok_s": 32.0,
    "e2e_p50_ms": 4000.0,
}


def _sample(**changes: object) -> dict:
    sample = dict(_SAMPLE)
    sample.update(changes)
    return sample


def _write(root: Path, doc: object, name: str = "010101") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "raw.json").write_text(json.dumps(doc), encoding="utf-8")


def _doc(*samples: dict) -> dict:
    return {"baseline": {"decode_b8": list(samples)}, "candidate": {}}


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_dividing_sample_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _doc(_sample()))
    assert arm(tmp_path) == []


def test_a_throughput_that_does_not_divide_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _doc(_sample(out_tok_s=40.0)))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101" in rows[0]
    assert "out_tok_s=40.0" in rows[0]


def test_a_latency_that_is_not_the_wall_time_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, _doc(_sample(e2e_p50_ms=3000.0)))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "e2e_p50_ms=3000.0" in rows[0]


def test_a_millisecond_rounding_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _doc(_sample(e2e_p50_ms=4000.04)))
    assert arm(tmp_path) == []


def test_a_zero_wall_time_is_not_judged(tmp_path: Path) -> None:
    _write(tmp_path, _doc(_sample(wall_s=0.0, out_tok_s=1.0, e2e_p50_ms=1.0)))
    assert arm(tmp_path) == []


def test_a_sample_missing_a_field_is_silent(tmp_path: Path) -> None:
    broken = _sample()
    del broken["out_tokens"]
    _write(tmp_path, _doc(broken))
    assert arm(tmp_path) == []


def test_a_field_that_is_not_a_number_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _doc(_sample(out_tokens="128", out_tok_s="32")))
    assert arm(tmp_path) == []


def test_a_boolean_is_not_a_number(tmp_path: Path) -> None:
    _write(tmp_path, _doc(_sample(out_tokens=True)))
    assert arm(tmp_path) == []


def test_the_candidate_side_is_read_too(tmp_path: Path) -> None:
    doc = {"baseline": {}, "candidate": {"decode_b1": [_sample(out_tok_s=1.0)]}}
    _write(tmp_path, doc)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "candidate.decode_b1" in rows[0]


def test_a_side_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"baseline": ["nope"], "candidate": None})
    assert arm(tmp_path) == []


def test_a_case_whose_samples_are_not_a_list_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"baseline": {"decode_b8": _sample()}})
    assert arm(tmp_path) == []


def test_a_sample_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, _doc(["nope"]))
    assert arm(tmp_path) == []


def test_a_document_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_sample()])
    assert arm(tmp_path) == []


def test_each_sample_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path, _doc(_sample(), _sample(out_tok_s=48.0)))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "decode_b8[1]" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_raw_sample_throughput_is_its_own_tokens_over_wall_unbound(root)" in text
    assert "bad_raw_sample_throughput_is_its_own_tokens_over_wall" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "its own fields do not produce" in text

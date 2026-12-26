"""A raw sample is written with the fields its cell's siblings carry."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _a_raw_sample_carries_the_fields_its_cell_carries_unbound as arm,
)

FULL = {
    "out_tokens": 128,
    "wall_s": 4.0,
    "out_tok_s": 32.0,
    "decode_tok_s": 30.0,
    "ttft_p50_ms": 1.0,
    "ttft_p99_ms": 2.0,
    "itl_p50_ms": 3.0,
    "itl_p99_ms": 4.0,
    "tpot_p50_ms": 5.0,
    "e2e_p50_ms": 6.0,
    "cpu_util": 90.0,
    "peak_rss_mb": 500.0,
}


def sample(**drop: object) -> dict[str, object]:
    return {k: v for k, v in FULL.items() if k not in drop}


def build(tmp_path: Path, sides: dict[str, object], name: str = "214604") -> Path:
    base = tmp_path / "benchmarks" / "results" / "gates" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "raw.json").write_text(json.dumps(sides), encoding="utf-8")
    return tmp_path


def cells() -> dict[str, object]:
    return {
        "baseline": {"decode_b8": [sample(), sample()]},
        "candidate": {"decode_b8": [sample(), sample()]},
    }


def test_whole_samples_are_clean(tmp_path: Path) -> None:
    assert arm(build(tmp_path, cells())) == []


def test_one_truncated_sample_is_flagged(tmp_path: Path) -> None:
    sides = cells()
    sides["baseline"]["decode_b8"] = [sample(), sample(peak_rss_mb=None)]
    report = arm(build(tmp_path, sides))
    assert len(report) == 1
    assert "baseline.decode_b8" in report[0]


def test_the_missing_field_is_named(tmp_path: Path) -> None:
    sides = cells()
    sides["candidate"]["decode_b8"] = [sample(), sample(peak_rss_mb=None)]
    assert "without peak_rss_mb" in arm(build(tmp_path, sides))[0]


def test_the_cell_names_the_run_that_wrote_it(tmp_path: Path) -> None:
    sides = cells()
    sides["candidate"]["decode_b8"] = [sample(), sample(cpu_util=None)]
    assert "gates/214604/raw.json" in arm(build(tmp_path, sides))[0]


def test_an_extra_field_is_named(tmp_path: Path) -> None:
    sides = cells()
    sides["baseline"]["decode_b8"] = [sample(), dict(sample(), extra_note="x")]
    report = arm(build(tmp_path, sides))
    assert len(report) == 1 and "with extra_note" in report[0]


def test_two_broken_samples_are_counted_apart_from_the_whole_one(tmp_path: Path) -> None:
    sides = cells()
    sides["baseline"]["decode_b8"] = [sample(), sample(), sample(wall_s=None)]
    assert "2 sample(s)" in arm(build(tmp_path, sides))[0]


def test_a_uniformly_short_cell_is_not_judged(tmp_path: Path) -> None:
    sides = {
        "baseline": {"decode_b8": [sample(peak_rss_mb=None), sample(peak_rss_mb=None)]},
        "candidate": {"decode_b8": [sample(peak_rss_mb=None), sample(peak_rss_mb=None)]},
    }
    assert arm(build(tmp_path, sides)) == []


def test_a_single_sample_is_whole_with_itself(tmp_path: Path) -> None:
    sides = {"baseline": {"decode_b8": [sample()]}, "candidate": {"decode_b8": [sample()]}}
    assert arm(build(tmp_path, sides)) == []


def test_an_empty_cell_is_not_judged(tmp_path: Path) -> None:
    sides = cells()
    sides["baseline"]["decode_b8"] = []
    assert arm(build(tmp_path, sides)) == []


def test_a_case_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    sides = cells()
    sides["baseline"]["decode_b8"] = dict(FULL)
    assert arm(build(tmp_path, sides)) == []


def test_a_sample_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    sides = cells()
    sides["baseline"]["decode_b8"] = [sample(), "not a sample"]
    assert arm(build(tmp_path, sides)) == []


def test_a_side_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, {"baseline": [sample()], "candidate": {"decode_b8": [sample()]}})) == []


def test_a_file_that_is_not_an_object_is_not_judged(tmp_path: Path) -> None:
    assert arm(build(tmp_path, [])) == []


def test_an_unreadable_file_is_skipped(tmp_path: Path) -> None:
    base = tmp_path / "benchmarks" / "results" / "gates" / "214604"
    base.mkdir(parents=True)
    (base / "raw.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_tree_without_a_gates_directory_is_clean(tmp_path: Path) -> None:
    assert arm(tmp_path) == []

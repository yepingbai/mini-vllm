"""Tests for the archived gate configuration arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_config_bar_unbound as arm  # noqa: E402

CASES = ["decode_b8", "decode_b1", "prefill_512"]
FLOORS = {"decode_b1": 0.98, "decode_b8": 0.98, "prefill_512": 0.95}


def _gate(root: Path, run: str, config) -> Path:
    gates = root / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    payload = {"run_id": run}
    if config is not ...:
        payload["config"] = config
    (gates / "comparison.json").write_text(json.dumps(payload), encoding="utf-8")
    return root


def _engine_config(**overrides):
    config = {
        "cases": list(CASES),
        "threads": 8,
        "prefix_cache": False,
        "floors": dict(FLOORS),
        "min_perf_index": 1.03,
        "max_cv": 0.08,
    }
    config.update(overrides)
    return config


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_the_engine_shape_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "125922", _engine_config())
    assert arm(tmp_path) == []


def test_reordered_cases_are_the_same_cases(tmp_path: Path) -> None:
    _gate(tmp_path, "125922", _engine_config(cases=list(reversed(CASES))))
    assert arm(tmp_path) == []


def test_an_older_file_without_a_bar_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "054005", {"cases": list(CASES), "threads": 8, "prefix_cache": False})
    assert arm(tmp_path) == []


def test_an_older_file_without_cases_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "054005", {"threads": 8})
    assert arm(tmp_path) == []


def test_a_missing_config_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "125922", ...)
    assert arm(tmp_path) == []


def test_a_file_without_a_dict_body_is_not_judged(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "125922"
    gates.mkdir(parents=True)
    (gates / "comparison.json").write_text(json.dumps([1, 2, 3]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_different_case_list_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "125922", _engine_config(cases=["decode_b8", "decode_b1"]))
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "125922" in problems[0] and "cases decode_b8,decode_b1" in problems[0]


def test_a_different_thread_count_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "125922", _engine_config(threads=4))
    problems = arm(tmp_path)
    assert len(problems) == 1 and "threads 4" in problems[0]


def test_prefix_cache_switched_on_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "125922", _engine_config(prefix_cache=True))
    problems = arm(tmp_path)
    assert len(problems) == 1 and "prefix_cache True" in problems[0]


def test_a_looser_floor_is_reported(tmp_path: Path) -> None:
    floors = dict(FLOORS)
    floors["decode_b8"] = 0.95
    _gate(tmp_path, "125922", _engine_config(floors=floors))
    problems = arm(tmp_path)
    assert len(problems) == 1 and "floors" in problems[0] and "0.95" in problems[0]


def test_a_looser_bar_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "125922", _engine_config(min_perf_index=1.02))
    problems = arm(tmp_path)
    assert len(problems) == 1 and "min_perf_index 1.02" in problems[0]


def test_a_looser_cv_limit_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "125922", _engine_config(max_cv=0.1))
    problems = arm(tmp_path)
    assert len(problems) == 1 and "max_cv 0.1" in problems[0]


def test_every_defect_of_one_file_is_named_together(tmp_path: Path) -> None:
    _gate(tmp_path, "125922", _engine_config(threads=4, min_perf_index=1.01))
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "threads 4" in problems[0] and "min_perf_index 1.01" in problems[0]


def test_the_real_archive_runs_the_engine_shape(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    if not (root / "benchmarks" / "results" / "gates").is_dir():
        return
    assert arm(root) == []

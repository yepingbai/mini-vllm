"""Tests for the gate config rounds arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_config_rounds_unbound as arm  # noqa: E402


def _gate(root: Path, run: str, document) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "comparison.json").write_text(json.dumps(document), encoding="utf-8")
    return root


def _configured(root: Path, run: str, rounds, **extra) -> Path:
    config = {"rounds": rounds, "cases": ["decode_b8", "decode_b1", "prefill_512"]}
    config.update(extra)
    return _gate(root, run, {"run_id": run, "config": config, "rounds": []})


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_four_rounds_is_silent(tmp_path: Path) -> None:
    _configured(tmp_path, "144430", 4)
    assert arm(tmp_path) == []


def test_two_rounds_is_reported(tmp_path: Path) -> None:
    _configured(tmp_path, "144430", 2)
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "gates/144430/comparison.json" in problems[0]
    assert "configures 2 round(s)" in problems[0]
    assert "sized for 4" in problems[0]


def test_eight_rounds_is_reported(tmp_path: Path) -> None:
    _configured(tmp_path, "065005", 8)
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "configures 8 round(s)" in problems[0]


def test_a_missing_rounds_field_is_not_judged(tmp_path: Path) -> None:
    _configured(tmp_path, "054005", None)
    assert arm(tmp_path) == []


def test_a_string_rounds_field_is_not_judged(tmp_path: Path) -> None:
    _configured(tmp_path, "054005", "4")
    assert arm(tmp_path) == []


def test_a_boolean_rounds_field_is_not_judged(tmp_path: Path) -> None:
    _configured(tmp_path, "054005", True)
    assert arm(tmp_path) == []


def test_a_file_without_a_config_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "054005", {"run_id": "054005", "rounds": []})
    assert arm(tmp_path) == []


def test_a_config_that_is_not_a_mapping_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "054005", {"run_id": "054005", "config": [4]})
    assert arm(tmp_path) == []


def test_a_non_mapping_artifact_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "144430", ["config", 4])
    assert arm(tmp_path) == []


def test_the_other_config_fields_do_not_change_the_verdict(tmp_path: Path) -> None:
    _configured(tmp_path, "144430", 4, threads=8, prefix_cache=False,
                min_perf_index=1.03, max_cv=0.08)
    assert arm(tmp_path) == []


def test_every_gate_is_judged_separately(tmp_path: Path) -> None:
    _configured(tmp_path, "144430", 4)
    _configured(tmp_path, "141346", 2)
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "141346" in problems[0]


def test_the_problems_are_named_in_run_id_order(tmp_path: Path) -> None:
    _configured(tmp_path, "144430", 3)
    _configured(tmp_path, "141346", 2)
    problems = arm(tmp_path)
    assert [p.split("/")[1] for p in problems] == ["141346", "144430"]


def test_a_zero_rounds_gate_is_reported(tmp_path: Path) -> None:
    _configured(tmp_path, "144430", 0)
    assert "configures 0 round(s)" in arm(tmp_path)[0]


def test_a_negative_rounds_gate_is_reported(tmp_path: Path) -> None:
    _configured(tmp_path, "144430", -1)
    assert "configures -1 round(s)" in arm(tmp_path)[0]

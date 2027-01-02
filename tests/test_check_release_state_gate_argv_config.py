"""Tests for the gate argv / config agreement arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_argv_config_unbound as arm  # noqa: E402


BASE_ARGV = ["scripts/run_gate.py", "--reps", "1", "--rounds", "4", "--accuracy"]


def _gate(root: Path, run: str, argv, config) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document = {
        "run_id": run,
        "provenance": {"argv": argv},
        "config": config,
    }
    (gate / "comparison.json").write_text(json.dumps(document), encoding="utf-8")
    return root


def _config(**over):
    config = {"rounds": 4, "reps": 1, "accuracy": True, "sentinel_cases": [],
              "consistency": {"rule": "median"}}
    config.update(over)
    return config


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_command_that_matches_its_config_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "151449", BASE_ARGV, _config())
    assert arm(tmp_path) == []


def test_an_argv_string_is_split(tmp_path: Path) -> None:
    _gate(tmp_path, "151449", " ".join(BASE_ARGV), _config())
    assert arm(tmp_path) == []


def test_a_rounds_mismatch_is_reported(tmp_path: Path) -> None:
    argv = ["scripts/run_gate.py", "--rounds", "2", "--accuracy"]
    _gate(tmp_path, "151449", argv, _config())
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "asks for --rounds 2" in problems[0]
    assert "config.rounds 4" in problems[0]


def test_a_reps_mismatch_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "151449", BASE_ARGV + ["--sentinel-cases"], _config(reps=2))
    problems = arm(tmp_path)
    assert any("asks for --reps 1" in p and "config.reps 2" in p for p in problems)


def test_accuracy_asked_but_config_says_no_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "151449", BASE_ARGV, _config(accuracy=False))
    problems = arm(tmp_path)
    assert any("asks for --accuracy" in p and "config.accuracy False" in p for p in problems)


def test_accuracy_not_asked_but_config_says_yes_is_reported(tmp_path: Path) -> None:
    argv = ["scripts/run_gate.py", "--rounds", "4"]
    _gate(tmp_path, "151449", argv, _config())
    problems = arm(tmp_path)
    assert any("does not ask for --accuracy" in p and "config.accuracy True" in p
               for p in problems)


def test_no_consistency_beside_a_recorded_rule_is_reported(tmp_path: Path) -> None:
    argv = BASE_ARGV + ["--no-consistency"]
    _gate(tmp_path, "151449", argv, _config())
    problems = arm(tmp_path)
    assert any("--no-consistency" in p and "records a consistency rule" in p
               for p in problems)


def test_no_consistency_beside_a_missing_rule_is_silent(tmp_path: Path) -> None:
    argv = BASE_ARGV + ["--no-consistency"]
    _gate(tmp_path, "151449", argv, _config(consistency=None))
    assert arm(tmp_path) == []


def test_sentinel_asked_but_none_recorded_is_reported(tmp_path: Path) -> None:
    argv = BASE_ARGV + ["--sentinel-cases"]
    _gate(tmp_path, "151449", argv, _config())
    problems = arm(tmp_path)
    assert any("asks for --sentinel-cases" in p and "records 0 sentinel case(s)" in p
               for p in problems)


def test_sentinel_not_asked_but_recorded_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "151449", BASE_ARGV, _config(sentinel_cases=["case-a"]))
    problems = arm(tmp_path)
    assert any("does not ask for --sentinel-cases" in p and "records 1 sentinel" in p
               for p in problems)


def test_sentinel_asked_and_recorded_is_silent(tmp_path: Path) -> None:
    argv = BASE_ARGV + ["--sentinel-cases", "case-a"]
    _gate(tmp_path, "151449", argv, _config(sentinel_cases=["case-a"]))
    assert arm(tmp_path) == []


def test_a_gate_without_provenance_is_not_judged(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "151449"
    gate.mkdir(parents=True)
    (gate / "comparison.json").write_text(
        json.dumps({"run_id": "151449", "config": {"rounds": 2}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_an_arg_value_missing_at_the_end_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "151449", ["scripts/run_gate.py", "--accuracy", "--rounds"],
          _config(rounds=2))
    assert arm(tmp_path) == []


def test_every_gate_is_judged_separately(tmp_path: Path) -> None:
    _gate(tmp_path, "151449", BASE_ARGV, _config())
    _gate(tmp_path, "145929", ["scripts/run_gate.py", "--rounds", "2", "--accuracy"],
          _config())
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "145929" in problems[0]

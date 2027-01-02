"""Tests for the gate warm-up contract arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_warmup_fields_unbound as arm  # noqa: E402


def _gate(root: Path, run: str, config) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "comparison.json").write_text(
        json.dumps({"run_id": run, "config": config}), encoding="utf-8"
    )
    return root


def _full(root: Path, run: str, **over) -> Path:
    config = {"rounds": 4, "burn_in": 1, "cooldown": 2.0, "min_samples": 2}
    config.update(over)
    return _gate(root, run, config)


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_full_warm_up_contract_is_silent(tmp_path: Path) -> None:
    _full(tmp_path, "145929")
    assert arm(tmp_path) == []


def test_the_older_schema_declaring_none_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "054005", {"rounds": 4, "threads": 8})
    assert arm(tmp_path) == []


def test_explicit_nulls_count_as_absent(tmp_path: Path) -> None:
    _gate(tmp_path, "054005", {"rounds": 4, "burn_in": None,
                               "cooldown": None, "min_samples": None})
    assert arm(tmp_path) == []


def test_a_burn_in_without_min_samples_is_reported(tmp_path: Path) -> None:
    _full(tmp_path, "145929", min_samples=None)
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "gates/145929/comparison.json" in problems[0]
    assert "declares burn_in, cooldown but not min_samples" in problems[0]


def test_a_cooldown_alone_is_reported(tmp_path: Path) -> None:
    _gate(tmp_path, "145929", {"rounds": 4, "burn_in": None,
                               "cooldown": 2.0, "min_samples": None})
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "declares cooldown but not burn_in, min_samples" in problems[0]


def test_two_of_three_is_reported(tmp_path: Path) -> None:
    _full(tmp_path, "145929", cooldown=None)
    assert "not cooldown" in arm(tmp_path)[0]


def test_a_zero_burn_in_still_counts_as_declared(tmp_path: Path) -> None:
    _full(tmp_path, "145929", burn_in=0)
    assert arm(tmp_path) == []


def test_a_config_without_any_of_the_three_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "145929", {"rounds": 4})
    assert arm(tmp_path) == []


def test_a_file_without_a_config_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "145929", None)
    assert arm(tmp_path) == []


def test_a_config_that_is_not_a_mapping_is_not_judged(tmp_path: Path) -> None:
    _gate(tmp_path, "145929", [1, 2.0, 2])
    assert arm(tmp_path) == []


def test_a_non_mapping_artifact_is_not_judged(tmp_path: Path) -> None:
    gate = tmp_path / "benchmarks" / "results" / "gates" / "145929"
    gate.mkdir(parents=True)
    (gate / "comparison.json").write_text(json.dumps(["config"]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_every_gate_is_judged_separately(tmp_path: Path) -> None:
    _full(tmp_path, "145929")
    _full(tmp_path, "144430", burn_in=None)
    problems = arm(tmp_path)
    assert len(problems) == 1
    assert "144430" in problems[0]


def test_the_problems_are_named_in_run_id_order(tmp_path: Path) -> None:
    _full(tmp_path, "145929", burn_in=None)
    _full(tmp_path, "144430", burn_in=None)
    problems = arm(tmp_path)
    assert [p.split("/")[1] for p in problems] == ["144430", "145929"]


def test_the_other_config_fields_do_not_change_the_verdict(tmp_path: Path) -> None:
    _full(tmp_path, "145929", threads=8, prefix_cache=False, reps=1,
          cases=["decode_b8", "decode_b1", "prefill_512"], min_perf_index=1.03,
          max_cv=0.08)
    assert arm(tmp_path) == []

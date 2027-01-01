"""A comparison's accuracy block must be the sweep the archive keeps beside it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import check_release_state as crs


def _write(root: Path, run: str, block: dict, sweep: dict, *, embedded: bool = True) -> None:
    directory = root / "benchmarks/results/gates" / run
    directory.mkdir(parents=True, exist_ok=True)
    comparison = {"run_id": run, "schema_version": 1}
    if embedded:
        comparison["accuracy"] = block
    (directory / "comparison.json").write_text(json.dumps(comparison))
    (directory / "accuracy.json").write_text(json.dumps(sweep))


def _block() -> dict:
    return {
        "exact": 12,
        "total": 12,
        "token_agreement": 0.9981,
        "invalid_token_ids": 0,
        "mode": "greedy",
        "passed": True,
        "golden_sha256": "a" * 64,
        "model_sha256": "b" * 64,
        "repo": ".",
        "git_branch": "bench-dev-improved-105717-agent1",
        "git_commit": "c" * 40,
        "duration_s": 11.5,
    }


def test_agreeing_copies_pass(tmp_path: Path) -> None:
    _write(tmp_path, "105717", _block(), dict(_block()))
    assert crs._a_comparison_accuracy_block_is_the_sweep_beside_it_unbound(tmp_path) == []


def test_missing_gates_tree_is_not_judged(tmp_path: Path) -> None:
    assert crs._a_comparison_accuracy_block_is_the_sweep_beside_it_unbound(tmp_path) == []


def test_missing_sweep_is_not_judged(tmp_path: Path) -> None:
    directory = tmp_path / "benchmarks/results/gates/105717"
    directory.mkdir(parents=True)
    (directory / "comparison.json").write_text(json.dumps({"accuracy": _block()}))
    assert crs._a_comparison_accuracy_block_is_the_sweep_beside_it_unbound(tmp_path) == []


def test_missing_embedded_block_is_not_judged(tmp_path: Path) -> None:
    _write(tmp_path, "105717", _block(), dict(_block()), embedded=False)
    assert crs._a_comparison_accuracy_block_is_the_sweep_beside_it_unbound(tmp_path) == []


def test_embedded_block_not_a_mapping_is_not_judged(tmp_path: Path) -> None:
    _write(tmp_path, "105717", _block(), dict(_block()))
    path = tmp_path / "benchmarks/results/gates/105717/comparison.json"
    path.write_text(json.dumps({"accuracy": [_block()]}))
    assert crs._a_comparison_accuracy_block_is_the_sweep_beside_it_unbound(tmp_path) == []


def test_field_only_in_one_copy_is_not_judged(tmp_path: Path) -> None:
    block = _block()
    block.pop("repo")
    _write(tmp_path, "105717", block, dict(_block()))
    assert crs._a_comparison_accuracy_block_is_the_sweep_beside_it_unbound(tmp_path) == []


def test_the_two_clock_fields_are_left_alone(tmp_path: Path) -> None:
    block = _block()
    sweep = dict(_block())
    block["git_commit"] = "d" * 40
    block["duration_s"] = 99.0
    _write(tmp_path, "105717", block, sweep)
    assert crs._a_comparison_accuracy_block_is_the_sweep_beside_it_unbound(tmp_path) == []


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("exact", 11),
        ("total", 13),
        ("token_agreement", 0.5),
        ("invalid_token_ids", 2),
        ("mode", "sampling"),
        ("passed", False),
        ("golden_sha256", "e" * 64),
        ("model_sha256", "f" * 64),
        ("repo", "/somewhere/else"),
        ("git_branch", "bench-dev-improved-999999-agent1"),
    ],
)
def test_a_disagreeing_field_is_reported(tmp_path: Path, field: str, value: object) -> None:
    block = _block()
    block[field] = value
    _write(tmp_path, "105717", block, dict(_block()))
    bad = crs._a_comparison_accuracy_block_is_the_sweep_beside_it_unbound(tmp_path)
    assert len(bad) == 1
    assert "gates/105717/comparison.json" in bad[0]
    assert field in bad[0]


def test_the_message_names_both_readings(tmp_path: Path) -> None:
    block = _block()
    block["exact"] = 9
    _write(tmp_path, "105717", block, dict(_block()))
    bad = crs._a_comparison_accuracy_block_is_the_sweep_beside_it_unbound(tmp_path)
    assert "9" in bad[0]
    assert "12" in bad[0]


def test_one_run_reports_every_disagreeing_field(tmp_path: Path) -> None:
    block = _block()
    block["exact"] = 1
    block["passed"] = False
    _write(tmp_path, "105717", block, dict(_block()))
    bad = crs._a_comparison_accuracy_block_is_the_sweep_beside_it_unbound(tmp_path)
    assert len(bad) == 2


def test_each_run_is_named_apart(tmp_path: Path) -> None:
    first = _block()
    first["total"] = 1
    second = _block()
    second["mode"] = "sampling"
    _write(tmp_path, "105717", first, dict(_block()))
    _write(tmp_path, "105718", second, dict(_block()))
    bad = crs._a_comparison_accuracy_block_is_the_sweep_beside_it_unbound(tmp_path)
    assert len(bad) == 2
    assert any("105717" in line for line in bad)
    assert any("105718" in line for line in bad)


def test_a_comparison_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    directory = tmp_path / "benchmarks/results/gates/105717"
    directory.mkdir(parents=True)
    (directory / "comparison.json").write_text(json.dumps([1, 2]))
    (directory / "accuracy.json").write_text(json.dumps(_block()))
    assert crs._a_comparison_accuracy_block_is_the_sweep_beside_it_unbound(tmp_path) == []


def test_a_sweep_that_is_not_a_mapping_is_skipped(tmp_path: Path) -> None:
    _write(tmp_path, "105717", _block(), {})
    (tmp_path / "benchmarks/results/gates/105717/accuracy.json").write_text(json.dumps([1]))
    assert crs._a_comparison_accuracy_block_is_the_sweep_beside_it_unbound(tmp_path) == []


def test_the_arm_is_wired_into_the_report() -> None:
    names = {
        node.name
        for node in __import__("ast").parse(Path(crs.__file__).read_text()).body
        if hasattr(node, "name")
    }
    assert "_a_comparison_accuracy_block_is_the_sweep_beside_it_unbound" in names


def test_the_arm_is_named_in_the_source_report() -> None:
    text = Path(crs.__file__).read_text()
    assert "bad_a_comparison_accuracy_block_is_the_sweep_beside_it" in text
    assert "accuracy block is the sweep the archive keeps beside it" in text


def test_the_archive_agrees(tmp_path: Path) -> None:
    repo = Path(crs.__file__).resolve().parent.parent
    gates = repo / "benchmarks/results/gates"
    if not gates.is_dir():
        pytest.skip("no archive in this checkout")
    assert crs._a_comparison_accuracy_block_is_the_sweep_beside_it_unbound(repo) == []


def test_a_passing_block_against_a_failing_sweep_is_reported(tmp_path: Path) -> None:
    sweep = dict(_block())
    sweep["passed"] = False
    _write(tmp_path, "105717", _block(), sweep)
    bad = crs._a_comparison_accuracy_block_is_the_sweep_beside_it_unbound(tmp_path)
    assert len(bad) == 1
    assert "passed" in bad[0]


def test_several_runs_are_read_independently(tmp_path: Path) -> None:
    clean = _block()
    _write(tmp_path, "105717", clean, dict(_block()))
    dirty = _block()
    dirty["token_agreement"] = 0.25
    _write(tmp_path, "105718", dirty, dict(_block()))
    bad = crs._a_comparison_accuracy_block_is_the_sweep_beside_it_unbound(tmp_path)
    assert len(bad) == 1
    assert "105718" in bad[0]

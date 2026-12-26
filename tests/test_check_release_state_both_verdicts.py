"""A run's directory holds one verdict file, not two.

``no_gate.json`` and ``gate.json`` are the two answers to "did this round gate";
1367 run directories hold one or neither and none holds both.  The pins hold
one-file directories green, a both-file directory red, and empty ones unjudged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _dir(root, run, names):
    gate = Path(root) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    for name in names:
        (gate / name).write_text(json.dumps({"kind": name.split(".")[0]}))
    return gate


def test_a_no_gate_round_is_green(tmp_path):
    _dir(tmp_path, "120000", ["no_gate.json"])
    assert crs._gate_artifacts_both_unbound(tmp_path) == []


def test_a_gated_round_is_green(tmp_path):
    _dir(tmp_path, "120001", ["gate.json"])
    assert crs._gate_artifacts_both_unbound(tmp_path) == []


def test_an_empty_directory_is_not_judged(tmp_path):
    _dir(tmp_path, "120002", [])
    assert crs._gate_artifacts_both_unbound(tmp_path) == []


def test_both_files_in_one_directory_are_red(tmp_path):
    _dir(tmp_path, "120003", ["no_gate.json", "gate.json"])
    problems = crs._gate_artifacts_both_unbound(tmp_path)
    assert len(problems) == 1 and "both" in problems[0]


def test_the_problem_names_the_run(tmp_path):
    _dir(tmp_path, "120004", ["no_gate.json", "gate.json"])
    assert "120004" in crs._gate_artifacts_both_unbound(tmp_path)[0]


def test_one_red_directory_among_green_ones_is_reported_once(tmp_path):
    _dir(tmp_path, "120005", ["no_gate.json"])
    _dir(tmp_path, "120006", ["gate.json"])
    _dir(tmp_path, "120007", ["no_gate.json", "gate.json"])
    assert len(crs._gate_artifacts_both_unbound(tmp_path)) == 1


def test_other_artifact_names_are_not_verdict_files(tmp_path):
    _dir(tmp_path, "120008", ["no_gate.json", "comparison.json", "pytest.json"])
    assert crs._gate_artifacts_both_unbound(tmp_path) == []


def test_a_missing_gates_tree_is_green(tmp_path):
    assert crs._gate_artifacts_both_unbound(tmp_path) == []


def test_the_real_archive_is_green():
    assert crs._gate_artifacts_both_unbound(ROOT) == []


def test_the_archive_holds_one_verdict_per_run():
    totals = {"both": 0, "one": 0}
    for directory in (ROOT / "benchmarks/results/gates").glob("*"):
        if not directory.is_dir():
            continue
        held = sum(1 for name in ("no_gate.json", "gate.json") if (directory / name).exists())
        if held == 2:
            totals["both"] += 1
        elif held == 1:
            totals["one"] += 1
    assert totals["both"] == 0
    assert totals["one"] >= 1200


def test_the_arm_is_wired_into_the_check_list():
    source = (ROOT / "scripts" / "check_release_state.py").read_text()
    assert "bad_both_verdicts" in source

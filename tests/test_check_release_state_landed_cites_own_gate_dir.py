"""Tests for the landed arm: landed gate paths belong to the round's own directory."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = getattr(crs, "_a_landed_files_cite_only_its_own_gate_dir" + "_unbound")


def write_decision(root: Path, run_id: str, files: object, approve: bool = True) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    doc = {"cycle": run_id}
    if approve:
        doc["approved"] = {"landed": {"files": files}}
    (gates / "proposals_decision.json").write_text(json.dumps(doc), encoding="utf-8")


def test_its_own_landed_paths_are_silent(tmp_path: Path) -> None:
    write_decision(
        tmp_path,
        "165336",
        [
            "benchmarks/results/gates/165336/no_gate.json",
            "scripts/check_release_state.py",
            "tests/test_alpha.py",
        ],
    )
    assert arm(tmp_path) == []


def test_a_foreign_landed_path_is_reported(tmp_path: Path) -> None:
    write_decision(tmp_path, "165336", ["benchmarks/results/gates/163028/pytest.json"])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "163028" in bad[0]


def test_the_message_quotes_the_round_and_the_path(tmp_path: Path) -> None:
    write_decision(tmp_path, "165336", ["benchmarks/results/gates/163028/pytest.json"])
    message = arm(tmp_path)[0]
    assert "165336" in message
    assert "benchmarks/results/gates/163028/pytest.json" in message


def test_the_message_says_what_is_wrong(tmp_path: Path) -> None:
    write_decision(tmp_path, "165336", ["benchmarks/results/gates/163028/pytest.json"])
    assert "another cycle" in arm(tmp_path)[0] or "other" in arm(tmp_path)[0]


def test_two_foreign_paths_are_two_findings(tmp_path: Path) -> None:
    write_decision(
        tmp_path,
        "165336",
        [
            "benchmarks/results/gates/163028/no_gate.json",
            "benchmarks/results/gates/163028/pytest.json",
        ],
    )
    assert len(arm(tmp_path)) == 2


def test_a_retry_suffix_directory_counts_as_a_round(tmp_path: Path) -> None:
    write_decision(tmp_path, "165336", ["benchmarks/results/gates/163028-r2/pytest.json"])
    assert len(arm(tmp_path)) == 1


def test_a_decision_without_an_approved_object_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "165336", None, approve=False)
    assert arm(tmp_path) == []


def test_a_decision_without_a_landed_list_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "165336"
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": "p1"}}), encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_a_landed_list_that_is_not_a_list_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "165336", "benchmarks/results/gates/163028/pytest.json")
    assert arm(tmp_path) == []


def test_a_decision_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "165336"
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "proposals_decision.json").write_text(json.dumps(["x"]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_decision_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "165336"
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "proposals_decision.json").write_text("{nope", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_string_entry_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "165336", ["scripts/check_release_state.py", 7])
    assert arm(tmp_path) == []


def test_a_path_outside_the_gate_tree_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "165336", ["docs/CYCLE_RUNBOOK.md", "scripts/run_gate.py"])
    assert arm(tmp_path) == []


def test_a_named_directory_that_is_not_a_run_id_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "165336", ["benchmarks/results/gates/probe/summary.json"])
    assert arm(tmp_path) == []


def test_a_prose_mention_is_skipped(tmp_path: Path) -> None:
    write_decision(tmp_path, "165336", ["see benchmarks/results/gates/163028/ for details"])
    assert arm(tmp_path) == []


def test_a_missing_decision_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "165336"
    gates.mkdir(parents=True, exist_ok=True)
    assert arm(tmp_path) == []


def test_every_round_is_reported_in_order(tmp_path: Path) -> None:
    write_decision(tmp_path, "120000", ["benchmarks/results/gates/090000/a.json"])
    write_decision(tmp_path, "090001", ["benchmarks/results/gates/080000/b.json"])
    bad = arm(tmp_path)
    assert len(bad) == 2
    assert "090001" in bad[0]
    assert "120000" in bad[1]


def test_a_good_round_beside_a_bad_one_is_silent(tmp_path: Path) -> None:
    write_decision(tmp_path, "090000", ["benchmarks/results/gates/090000/no_gate.json"])
    write_decision(tmp_path, "120000", ["benchmarks/results/gates/163028/x.json"])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "120000" in bad[0]

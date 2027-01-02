"""Tests for the gate baseline ancestry arm."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_baseline_is_a_commit_its_candidate_builds_on_unbound as arm,
)


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True
    )
    return out.stdout.strip()


def _repo(tmp_path: Path) -> Path:
    root = tmp_path
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "a.txt").write_text("a\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    return root


def _commit(repo: Path, name: str) -> str:
    (repo / name).write_text(name, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", name)
    return _git(repo, "rev-parse", "HEAD")


def _write(
    root: Path,
    run: str = "010101",
    base: object = None,
    cand: object = None,
) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run
    gates.mkdir(parents=True, exist_ok=True)
    (gates / "comparison.json").write_text(
        json.dumps({"run_id": run, "baseline": {"sha": base},
                    "candidate": {"sha": cand}}),
        encoding="utf-8",
    )


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_baseline_the_candidate_builds_on_is_silent(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    base = _git(root, "rev-parse", "HEAD")
    cand = _commit(root, "b.txt")
    _write(root, base=base, cand=cand)
    assert arm(root) == []


def test_a_baseline_from_another_branch_is_reported(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _git(root, "checkout", "-q", "-b", "side")
    side = _commit(root, "side.txt")
    _git(root, "checkout", "-q", "-")
    cand = _commit(root, "b.txt")
    _write(root, base=side, cand=cand)
    rows = arm(root)
    assert len(rows) == 1
    assert "010101" in rows[0]
    assert "ancestor" in rows[0]


def test_a_baseline_ahead_of_the_candidate_is_reported(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    base = _commit(root, "b.txt")
    cand = _git(root, "rev-parse", "HEAD~1")
    _write(root, base=base, cand=cand)
    assert len(arm(root)) == 1


def test_the_same_commit_on_both_sides_is_silent(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    base = _git(root, "rev-parse", "HEAD")
    _write(root, base=base, cand=base)
    assert arm(root) == []


def test_a_baseline_git_cannot_resolve_is_out_of_scope(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    cand = _commit(root, "b.txt")
    _write(root, base="0" * 40, cand=cand)
    assert arm(root) == []


def test_a_candidate_git_cannot_resolve_is_out_of_scope(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    base = _git(root, "rev-parse", "HEAD")
    _write(root, base=base, cand="1" * 40)
    assert arm(root) == []


def test_a_gate_without_a_baseline_is_out_of_scope(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    cand = _commit(root, "b.txt")
    _write(root, base=None, cand=cand)
    assert arm(root) == []


def test_a_gate_without_a_candidate_is_out_of_scope(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    base = _git(root, "rev-parse", "HEAD")
    _write(root, base=base, cand=None)
    assert arm(root) == []


def test_a_baseline_that_is_not_a_string_is_out_of_scope(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    cand = _commit(root, "b.txt")
    _write(root, base=12345, cand=cand)
    assert arm(root) == []


def test_a_baseline_block_that_is_not_a_mapping_is_out_of_scope(
    tmp_path: Path,
) -> None:
    root = _repo(tmp_path)
    cand = _commit(root, "b.txt")
    gates = root / "benchmarks" / "results" / "gates" / "010101"
    gates.mkdir(parents=True)
    (gates / "comparison.json").write_text(
        json.dumps({"run_id": "010101", "baseline": "main", "candidate": {"sha": cand}}),
        encoding="utf-8",
    )
    assert arm(root) == []


def test_a_comparison_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    gates = root / "benchmarks" / "results" / "gates" / "010101"
    gates.mkdir(parents=True)
    (gates / "comparison.json").write_text("not json", encoding="utf-8")
    assert arm(root) == []


def test_a_comparison_that_is_not_a_mapping_is_out_of_scope(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    gates = root / "benchmarks" / "results" / "gates" / "010101"
    gates.mkdir(parents=True)
    (gates / "comparison.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    assert arm(root) == []


def test_each_gate_is_read_separately(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    base = _git(root, "rev-parse", "HEAD")
    cand = _commit(root, "b.txt")
    _write(root, run="010101", base=base, cand=cand)
    _git(root, "checkout", "-q", "-b", "side")
    side = _commit(root, "side.txt")
    _write(root, run="010102", base=side, cand=cand)
    rows = arm(root)
    assert len(rows) == 1
    assert "010102" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_baseline_is_a_commit_its_candidate_builds_on_unbound(root)" in text
    assert "bad_gate_baseline_is_a_commit_its_candidate_builds_on" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate divides a candidate by a baseline it does not build on" in text

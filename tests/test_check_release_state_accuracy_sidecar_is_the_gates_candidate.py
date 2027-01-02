"""Tests for the archived-accuracy-run identity arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _gate_accuracy_sidecar_names_its_own_candidate_unbound as arm,
)

_CANDIDATE = {
    "repo": "/repo",
    "sha": "a" * 40,
    "branch": "bench-dev-improved-010101-agent1",
    "dirty": False,
}
_GATE = {
    "run_id": "010101",
    "model": "/models/Qwen3-0.6B",
    "model_sha256": "b" * 64,
    "candidate": _CANDIDATE,
}
_SIDECAR = {
    "kind": "accuracy",
    "repo": "/repo",
    "git_commit": "a" * 40,
    "git_branch": "bench-dev-improved-010101-agent1",
    "git_dirty": False,
    "model": "/models/Qwen3-0.6B",
    "model_sha256": "b" * 64,
    "exact": 12,
    "total": 12,
    "passed": True,
}


def _write(root: Path, gate: object = None, sidecar: object = None,
           name: str = "010101") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "comparison.json").write_text(
        json.dumps(_GATE if gate is None else gate), encoding="utf-8"
    )
    if sidecar is not False:
        (folder / "accuracy.json").write_text(
            json.dumps(_SIDECAR if sidecar is None else sidecar), encoding="utf-8"
        )


def _with(**changes: object) -> dict:
    doc = dict(_SIDECAR)
    doc.update(changes)
    return doc


def test_no_gates_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_agreeing_sidecar_is_silent(tmp_path: Path) -> None:
    _write(tmp_path)
    assert arm(tmp_path) == []


def test_a_missing_sidecar_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, sidecar=False)
    assert arm(tmp_path) == []


def test_a_sidecar_that_is_not_an_object_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, sidecar=["nope"])
    assert arm(tmp_path) == []


def test_a_gate_without_a_candidate_block_is_silent(tmp_path: Path) -> None:
    gate = {k: v for k, v in _GATE.items() if k != "candidate"}
    _write(tmp_path, gate=gate)
    assert arm(tmp_path) == []


def test_another_repo_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, sidecar=_with(repo="/elsewhere"))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010101/accuracy.json" in rows[0]
    assert "/elsewhere" in rows[0]


def test_another_branch_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, sidecar=_with(git_branch="bench-dev-improved-020202-agent2"))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "bench-dev-improved-020202-agent2" in rows[0]


def test_a_clean_sidecar_on_another_commit_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, sidecar=_with(git_commit="c" * 40))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "c" * 40 in rows[0]


def test_a_dirty_sidecar_may_name_another_commit(tmp_path: Path) -> None:
    _write(tmp_path, sidecar=_with(git_dirty=True, git_commit="c" * 40))
    assert arm(tmp_path) == []


def test_a_sidecar_that_does_not_say_whether_it_was_dirty_may_name_another_commit(
    tmp_path: Path,
) -> None:
    doc = _with(git_commit="c" * 40)
    del doc["git_dirty"]
    _write(tmp_path, sidecar=doc)
    assert arm(tmp_path) == []


def test_another_checkpoint_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, sidecar=_with(model="/models/Other-1.5B"))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "/models/Other-1.5B" in rows[0]


def test_another_checkpoint_digest_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, sidecar=_with(model_sha256="d" * 64))
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "d" * 64 in rows[0]


def test_an_absent_value_on_either_side_is_silent(tmp_path: Path) -> None:
    doc = _with()
    del doc["model_sha256"]
    gate = dict(_GATE)
    del gate["model"]
    _write(tmp_path, gate=gate, sidecar=doc)
    assert arm(tmp_path) == []


def test_a_non_string_value_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, sidecar=_with(repo=7, git_branch=None))
    assert arm(tmp_path) == []


def test_each_gate_is_read_separately(tmp_path: Path) -> None:
    _write(tmp_path)
    _write(tmp_path, sidecar=_with(repo="/elsewhere"), name="010102")
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "010102" in rows[0]


def test_several_disagreements_of_one_gate_are_all_reported(tmp_path: Path) -> None:
    _write(tmp_path, sidecar=_with(repo="/elsewhere", model="/models/Other-1.5B"))
    rows = arm(tmp_path)
    assert len(rows) == 2
    joined = "\n".join(rows)
    assert "the repo it ran in" in joined
    assert "the checkpoint" in joined


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_accuracy_sidecar_names_its_own_candidate_unbound(root)" in text
    assert "bad_gate_accuracy_sidecar_names_its_own_candidate" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "names a different tree than the gate timed" in text

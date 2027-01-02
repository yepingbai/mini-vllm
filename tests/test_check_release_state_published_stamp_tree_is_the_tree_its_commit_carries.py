"""Tests for the publish-stamp-tree-is-its-commit's-tree arm."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._published_stamp_tree_is_the_tree_its_commit_carries_unbound


def _write(root: Path, stamp: object, name: str = "035712") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pytest.json").write_text(json.dumps({"published": stamp}), encoding="utf-8")


def _fake(carried):
    def helper(root, sha):
        return carried.get(sha)

    return helper


HEAD = "a" * 40
TREE = "b" * 40


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_stamp_without_a_published_block_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "035712"
    folder.mkdir(parents=True)
    (folder / "pytest.json").write_text(json.dumps({"passed": 1}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_published_block_that_is_not_a_mapping_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, ["a"])
    assert arm(tmp_path) == []


def test_a_stamp_without_a_tree_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"final_head": HEAD})
    assert arm(tmp_path) == []


def test_a_stamp_without_a_head_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"final_tree": TREE})
    assert arm(tmp_path) == []


def test_an_abbreviated_id_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"final_head": HEAD[:7], "final_tree": TREE})
    assert arm(tmp_path) == []


def test_a_tree_that_is_not_an_object_name_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"final_head": HEAD, "final_tree": "HEAD"})
    assert arm(tmp_path) == []


def test_a_matching_pair_is_silent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(crs, "_tree_carried_by_commit", _fake({HEAD: TREE}))
    _write(tmp_path, {"final_head": HEAD, "final_tree": TREE})
    assert arm(tmp_path) == []


def test_a_mismatched_pair_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(crs, "_tree_carried_by_commit", _fake({HEAD: "c" * 40}))
    _write(tmp_path, {"final_head": HEAD, "final_tree": TREE})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "035712" in bad[0]
    assert TREE in bad[0]
    assert "c" * 40 in bad[0]


def test_a_commit_this_clone_does_not_hold_is_silent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(crs, "_tree_carried_by_commit", _fake({}))
    _write(tmp_path, {"final_head": HEAD, "final_tree": TREE})
    assert arm(tmp_path) == []


def test_one_mismatched_stamp_among_good_ones_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sandbox = {HEAD: TREE, "d" * 40: "e" * 40}
    monkeypatch.setattr(crs, "_tree_carried_by_commit", lambda root, sha: sandbox.get(sha))
    _write(tmp_path, {"final_head": HEAD, "final_tree": TREE}, name="035712")
    _write(tmp_path, {"final_head": "d" * 40, "final_tree": TREE}, name="035713")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "gates/035713/pytest.json" in bad[0]


def test_an_unreadable_artifact_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "035712"
    folder.mkdir(parents=True)
    (folder / "pytest.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def _repo(tmp_path: Path) -> tuple[Path, str, str]:
    root = tmp_path / "repo"
    root.mkdir()
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}
    for args in (["init", "-q"], ["add", "-A"]):
        subprocess.run(["git", "-C", str(root), *args], check=True, env=env)
    (root / "f.txt").write_text("one\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(root), "commit", "-qm", "one"], check=True, env=env)
    head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                          capture_output=True, text=True, check=True).stdout.strip()
    tree = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD^{tree}"],
                          capture_output=True, text=True, check=True).stdout.strip()
    return root, head, tree


def test_the_helper_reads_the_tree_a_real_commit_carries(tmp_path: Path) -> None:
    root, head, tree = _repo(tmp_path)
    assert crs._tree_carried_by_commit(root, head) == tree


def test_the_helper_is_silent_for_an_unknown_object(tmp_path: Path) -> None:
    root, _head, _tree = _repo(tmp_path)
    assert crs._tree_carried_by_commit(root, "f" * 40) is None


def test_the_helper_is_silent_outside_a_repository(tmp_path: Path) -> None:
    outside = tmp_path / "plain"
    outside.mkdir()
    assert crs._tree_carried_by_commit(outside, HEAD) is None


def test_a_real_repository_pairing_the_wrong_tree_is_reported(tmp_path: Path) -> None:
    root, head, tree = _repo(tmp_path)
    _write(root, {"final_head": head, "final_tree": tree})
    assert arm(root) == []
    _write(root, {"final_head": head, "final_tree": "0" * 40})
    bad = arm(root)
    assert len(bad) == 1
    assert tree in bad[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_published_stamp_tree_is_the_tree_its_commit_carries_unbound(root)" in text
    assert "bad_published_stamp_tree_is_the_tree_its_commit_carries" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a publish stamp's tree is not the tree its commit carries" in text

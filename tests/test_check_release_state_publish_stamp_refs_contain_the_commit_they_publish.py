"""Tests for the publish-stamp-refs-contain-their-commit arm."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._publish_stamp_refs_contain_the_commit_they_publish_unbound

HEAD = "a" * 40
BRANCH = "refs/heads/bench-dev-improved-041244-agent1"


def _write(root: Path, stamp: object, name: str = "041244") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pytest.json").write_text(json.dumps({"published": stamp}), encoding="utf-8")


def _holder(refs):
    return lambda root, sha: set(refs)


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_stamp_without_a_published_block_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "041244"
    folder.mkdir(parents=True)
    (folder / "pytest.json").write_text(json.dumps({"passed": 1}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_stamp_without_refs_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"final_head": HEAD})
    assert arm(tmp_path) == []


def test_a_stamp_with_empty_refs_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"final_head": HEAD, "refs_containing": []})
    assert arm(tmp_path) == []


def test_a_stamp_without_a_head_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"refs_containing": [BRANCH]})
    assert arm(tmp_path) == []


def test_an_abbreviated_head_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, {"final_head": HEAD[:8], "refs_containing": [BRANCH]})
    assert arm(tmp_path) == []


def test_an_unreadable_artifact_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "041244"
    folder.mkdir(parents=True)
    (folder / "pytest.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_ref_that_holds_the_head_is_silent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(crs, "_refs_containing_commit", _holder([BRANCH]))
    _write(tmp_path, {"final_head": HEAD, "refs_containing": [BRANCH]})
    assert arm(tmp_path) == []


def test_a_ref_that_does_not_hold_the_head_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(crs, "_refs_containing_commit", _holder([]))
    _write(tmp_path, {"final_head": HEAD, "refs_containing": [BRANCH]})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "041244" in bad[0]
    assert BRANCH in bad[0]


def test_one_bad_ref_among_good_ones_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = "refs/remotes/origin/prerelease"
    monkeypatch.setattr(crs, "_refs_containing_commit", _holder([BRANCH]))
    _write(tmp_path, {"final_head": HEAD, "refs_containing": [BRANCH, other]})
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert other in bad[0]
    assert BRANCH not in bad[0]


def test_an_unresolvable_head_is_silent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(crs, "_refs_containing_commit", lambda root, sha: None)
    _write(tmp_path, {"final_head": HEAD, "refs_containing": [BRANCH]})
    assert arm(tmp_path) == []


def test_a_ref_that_is_not_a_full_name_is_left_to_the_shape_arm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(crs, "_refs_containing_commit", _holder([]))
    _write(tmp_path, {"final_head": HEAD, "refs_containing": ["prerelease"]})
    assert arm(tmp_path) == []


def test_one_bad_stamp_among_good_ones_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    good = "refs/heads/other"
    monkeypatch.setattr(
        crs, "_refs_containing_commit", lambda root, sha: {good} if sha == HEAD else set()
    )
    _write(tmp_path, {"final_head": HEAD, "refs_containing": [good]}, name="041244")
    _write(tmp_path, {"final_head": "c" * 40, "refs_containing": [good]}, name="041245")
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "gates/041245/pytest.json" in bad[0]


def _repo(tmp_path: Path) -> tuple[Path, "subprocess.CompletedProcess[str]"]:
    root = tmp_path / "repo"
    root.mkdir()
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}

    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], check=True, env=env,
                              capture_output=True, text=True)

    git("init", "-q")
    (root / "f.txt").write_text("one\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "one")
    git("branch", "kept")
    return root, git


def test_the_helper_sees_the_ref_real_commits_are_left_on(tmp_path: Path) -> None:
    root, git = _repo(tmp_path)
    head = git("rev-parse", "HEAD").stdout.strip()
    holding = crs._refs_containing_commit(root, head)
    assert holding is not None
    assert "refs/heads/kept" in holding


def test_the_helper_is_silent_for_an_unknown_object(tmp_path: Path) -> None:
    root, _git = _repo(tmp_path)
    assert crs._refs_containing_commit(root, "f" * 40) is None


def test_the_helper_is_silent_outside_a_repository(tmp_path: Path) -> None:
    outside = tmp_path / "plain"
    outside.mkdir()
    assert crs._refs_containing_commit(outside, HEAD) is None


def test_a_real_repository_names_the_branch_the_round_sits_on(tmp_path: Path) -> None:
    root, git = _repo(tmp_path)
    head = git("rev-parse", "HEAD").stdout.strip()
    _write(root, {"final_head": head, "refs_containing": ["refs/heads/kept"]})
    assert arm(root) == []
    _write(root, {"final_head": head, "refs_containing": ["refs/heads/gone"]})
    bad = arm(root)
    assert len(bad) == 1
    assert "refs/heads/gone" in bad[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_publish_stamp_refs_contain_the_commit_they_publish_unbound(root)" in text
    assert "bad_publish_stamp_refs_contain_the_commit_they_publish" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a publish stamp names a ref that does not contain its commit" in text

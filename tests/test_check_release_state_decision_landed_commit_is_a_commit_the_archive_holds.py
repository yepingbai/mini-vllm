"""Tests for the decision-landed-commit-is-an-object arm."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._decision_landed_commit_is_a_commit_the_archive_holds_unbound

SHA = "a1b2c3d4" + "0" * 32


def _archive(tmp_path: Path, name: str = "archive") -> Path:
    """An archive rooted in a real, empty git repository."""
    root = tmp_path / name
    root.mkdir()
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    return root


def _write(root: Path, commit: object, name: str = "042951") -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "proposals_decision.json").write_text(
        json.dumps({"approved": {"id": "x", "landed": {"commit": commit, "files": ["a.py"]}}}),
        encoding="utf-8",
    )


def _holds(present: bool):
    return lambda root, sha: present


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_decision_without_a_landed_block_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "042951"
    folder.mkdir(parents=True)
    (folder / "proposals_decision.json").write_text(json.dumps({"approved": {"id": "x"}}),
                                                    encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_decision_without_a_commit_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, None)
    assert arm(tmp_path) == []


def test_a_pending_marker_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "PENDING")
    assert arm(tmp_path) == []


def test_a_placeholder_marker_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, "PLACEHOLDER")
    assert arm(tmp_path) == []


def test_an_unreadable_decision_is_silent(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "042951"
    folder.mkdir(parents=True)
    (folder / "proposals_decision.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_commit_the_clone_holds_is_silent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _archive(tmp_path)
    monkeypatch.setattr(crs, "_commit_object_exists_here", _holds(True))
    _write(root, SHA)
    assert arm(root) == []


def test_a_commit_the_clone_lacks_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _archive(tmp_path)
    monkeypatch.setattr(crs, "_commit_object_exists_here", _holds(False))
    _write(root, SHA)
    bad = arm(root)
    assert len(bad) == 1
    assert "042951" in bad[0]
    assert SHA in bad[0]


def test_a_short_hex_commit_is_judged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _archive(tmp_path)
    monkeypatch.setattr(crs, "_commit_object_exists_here", _holds(False))
    _write(root, "a1b2c3d")
    bad = arm(root)
    assert len(bad) == 1
    assert "a1b2c3d" in bad[0]


def test_a_value_that_is_not_hex_is_left_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _archive(tmp_path)
    monkeypatch.setattr(crs, "_commit_object_exists_here", _holds(False))
    _write(root, "not-a-sha")
    assert arm(root) == []


def test_one_dangling_decision_among_good_ones_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _archive(tmp_path)
    monkeypatch.setattr(
        crs, "_commit_object_exists_here", lambda root, sha: sha.endswith("0" * 32)
    )
    _write(root, SHA, name="042951")
    _write(root, "b" * 40, name="042952")
    bad = arm(root)
    assert len(bad) == 1
    assert "gates/042952/proposals_decision.json" in bad[0]


def _repo(tmp_path: Path):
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
    return root, git


def test_the_helper_opens_a_real_commit(tmp_path: Path) -> None:
    root, git = _repo(tmp_path)
    head = git("rev-parse", "HEAD").stdout.strip()
    assert crs._commit_object_exists_here(root, head) is True


def test_the_helper_refuses_a_name_that_is_not_there(tmp_path: Path) -> None:
    root, _git = _repo(tmp_path)
    assert crs._commit_object_exists_here(root, "f" * 40) is False


def test_an_archive_outside_a_repository_is_silent(tmp_path: Path) -> None:
    outside = tmp_path / "plain"
    outside.mkdir()
    _write(outside, SHA)
    assert arm(outside) == []


def test_a_real_repository_recording_its_own_commit_is_green(tmp_path: Path) -> None:
    root, git = _repo(tmp_path)
    head = git("rev-parse", "HEAD").stdout.strip()
    _write(root, head)
    assert arm(root) == []
    _write(root, "e" * 40)
    bad = arm(root)
    assert len(bad) == 1
    assert "e" * 40 in bad[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_decision_landed_commit_is_a_commit_the_archive_holds_unbound(root)" in text
    assert "bad_decision_landed_commit_is_a_commit_the_archive_holds" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a decision's landed commit is not a commit the archive holds" in text

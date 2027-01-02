"""Tests for the published refs/head reachability arm."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _published_refs_contain_the_head_they_name_unbound as arm  # noqa: E402


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    _git(root, "init", "-q")
    (root / "a.txt").write_text("a\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "one")
    _git(root, "branch", "prerelease")
    return root


def _receipt(root: Path, run: str, payload) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pytest.json").write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_receipt_without_a_published_stanza_is_ignored(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _receipt(root, "162815", {"files": 294})
    assert arm(root) == []


def test_an_empty_ref_list_is_ignored(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    head = _git(root, "rev-parse", "HEAD")
    _receipt(root, "162815", {"published": {"final_head": head, "refs_containing": []}})
    assert arm(root) == []


def test_a_ref_list_of_another_shape_is_ignored(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    head = _git(root, "rev-parse", "HEAD")
    _receipt(root, "162815", {"published": {"final_head": head, "refs_containing": "refs/heads/prerelease"}})
    assert arm(root) == []


def test_a_head_that_is_not_a_string_is_ignored(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _receipt(root, "162815", {"published": {"final_head": None, "refs_containing": ["refs/heads/prerelease"]}})
    assert arm(root) == []


def test_a_head_the_ref_holds_is_silent(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    head = _git(root, "rev-parse", "HEAD")
    _receipt(root, "162815", {"published": {"final_head": head, "refs_containing": ["refs/heads/prerelease"]}})
    assert arm(root) == []


def test_a_ref_that_moved_past_the_head_is_silent(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    head = _git(root, "rev-parse", "HEAD")
    (root / "a.txt").write_text("b\n", encoding="utf-8")
    _git(root, "commit", "-q", "-am", "two")
    _git(root, "branch", "-f", "prerelease", "HEAD")
    _receipt(root, "162815", {"published": {"final_head": head, "refs_containing": ["refs/heads/prerelease"]}})
    assert arm(root) == []


def test_a_ref_behind_the_head_is_one_finding(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _git(root, "branch", "old", "HEAD")
    (root / "a.txt").write_text("b\n", encoding="utf-8")
    _git(root, "commit", "-q", "-am", "two")
    head = _git(root, "rev-parse", "HEAD")
    _receipt(root, "162815", {"published": {"final_head": head, "refs_containing": ["refs/heads/old"]}})
    bad = arm(root)
    assert len(bad) == 1 and "not an ancestor" in bad[0] and "162815" in bad[0]


def test_a_ref_this_clone_lacks_is_one_finding(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    head = _git(root, "rev-parse", "HEAD")
    _receipt(root, "162815", {"published": {"final_head": head, "refs_containing": ["refs/heads/gone"]}})
    bad = arm(root)
    assert len(bad) == 1 and "does not hold" in bad[0]


def test_a_ref_named_twice_is_one_finding(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    head = _git(root, "rev-parse", "HEAD")
    _receipt(root, "162815", {"published": {
        "final_head": head,
        "refs_containing": ["refs/heads/prerelease", "refs/heads/prerelease"]}})
    bad = arm(root)
    assert len(bad) == 1 and "more than" in bad[0]


def test_the_same_ref_beside_two_receipts_is_judged_twice(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _git(root, "branch", "old", "HEAD")
    (root / "a.txt").write_text("b\n", encoding="utf-8")
    _git(root, "commit", "-q", "-am", "two")
    head = _git(root, "rev-parse", "HEAD")
    for run in ("162815", "162900"):
        _receipt(root, run, {"published": {"final_head": head, "refs_containing": ["refs/heads/old"]}})
    assert len(arm(root)) == 2


def test_a_blank_ref_entry_is_skipped(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    head = _git(root, "rev-parse", "HEAD")
    _receipt(root, "162815", {"published": {"final_head": head, "refs_containing": ["  "]}})
    assert arm(root) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_published_refs_contain_the_head_they_name_unbound(root)" in text
    assert "bad_published_refs_contain_the_head_they_name" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "names a ref that does not contain its head" in text

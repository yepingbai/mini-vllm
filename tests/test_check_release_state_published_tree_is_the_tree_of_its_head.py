"""Tests for the published head/tree agreement arm."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _published_tree_is_the_tree_of_its_head_unbound as arm  # noqa: E402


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
    return root


def _head_and_tree(root: Path) -> tuple[str, str]:
    return _git(root, "rev-parse", "HEAD"), _git(root, "rev-parse", "HEAD^{tree}")


def _receipt(root: Path, run: str, payload) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pytest.json").write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_receipt_without_a_published_stanza_is_ignored(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _receipt(root, "161215", {"files": 293})
    assert arm(root) == []


def test_a_stanza_that_is_not_an_object_is_ignored(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _receipt(root, "161215", {"published": ["HEAD"]})
    assert arm(root) == []


def test_a_stanza_with_only_a_head_is_ignored(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    head, _ = _head_and_tree(root)
    _receipt(root, "161215", {"published": {"final_head": head}})
    assert arm(root) == []


def test_a_blank_tree_is_ignored(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    head, _ = _head_and_tree(root)
    _receipt(root, "161215", {"published": {"final_head": head, "final_tree": "  "}})
    assert arm(root) == []


def test_a_matching_pair_is_silent(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    head, tree = _head_and_tree(root)
    _receipt(root, "161215", {"published": {"final_head": head, "final_tree": tree}})
    assert arm(root) == []


def test_a_padded_pair_is_read_as_stated(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    head, tree = _head_and_tree(root)
    _receipt(root, "161215", {"published": {"final_head": f" {head} ", "final_tree": f" {tree} "}})
    assert arm(root) == []


def test_a_tree_from_another_commit_is_one_finding(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    old_tree = _git(root, "rev-parse", "HEAD^{tree}")
    (root / "a.txt").write_text("b\n", encoding="utf-8")
    _git(root, "commit", "-q", "-am", "two")
    head, tree = _head_and_tree(root)
    assert tree != old_tree
    _receipt(root, "161215", {"published": {"final_head": head, "final_tree": old_tree}})
    bad = arm(root)
    assert len(bad) == 1 and "161215" in bad[0] and "other content" in bad[0]


def test_an_unopenable_head_is_one_finding(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _, tree = _head_and_tree(root)
    _receipt(root, "161215", {"published": {"final_head": "0" * 40, "final_tree": tree}})
    bad = arm(root)
    assert len(bad) == 1 and "no commit behind it" in bad[0]


def test_one_finding_beside_a_matching_pair_is_one(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    head, tree = _head_and_tree(root)
    _receipt(root, "161215", {"published": {"final_head": head, "final_tree": tree}})
    _receipt(root, "161300", {"published": {"final_head": head, "final_tree": tree + "0"}})
    _receipt(root, "161400", {"published": {"final_head": head, "final_tree": tree}})
    assert len(arm(root)) == 1


def test_the_same_bad_head_beside_two_receipts_is_two(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _, tree = _head_and_tree(root)
    _receipt(root, "161215", {"published": {"final_head": "f" * 40, "final_tree": tree}})
    _receipt(root, "161300", {"published": {"final_head": "f" * 40, "final_tree": tree}})
    assert len(arm(root)) == 2


def test_a_directory_without_a_receipt_is_ignored(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "benchmarks" / "results" / "gates" / "161215").mkdir(parents=True)
    assert arm(root) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_published_tree_is_the_tree_of_its_head_unbound(root)" in text
    assert "bad_published_tree_is_the_tree_of_its_head" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a publish receipt's tree is not the tree of its head" in text

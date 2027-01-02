"""Tests for the baseline-ancestry arm."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_baseline_is_a_commit_its_candidate_builds_on_unbound as arm,
)


def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    )
    return proc.stdout.strip()


def _repo(root: Path) -> tuple[str, str, str]:
    """Build a repo: ``main`` base, one child, and one unrelated root."""
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "a.txt").write_text("one\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "one")
    first = _git(root, "rev-parse", "HEAD")
    (root / "a.txt").write_text("two\n", encoding="utf-8")
    _git(root, "commit", "-q", "-am", "two")
    second = _git(root, "rev-parse", "HEAD")
    _git(root, "checkout", "-q", "--orphan", "side")
    (root / "b.txt").write_text("side\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "side")
    side = _git(root, "rev-parse", "HEAD")
    _git(root, "checkout", "-q", "main")
    return first, second, side


def _write(
    root: Path,
    bundle: str = "v001",
    baseline_sha: object = "BASE",
    candidate_sha: object = "CAND",
    manifest: bool = True,
) -> None:
    d = root / "benchmarks" / "results" / "versions" / bundle
    d.mkdir(parents=True, exist_ok=True)
    if manifest:
        (d / "manifest.json").write_text(
            json.dumps(
                {"version": bundle, "baseline_sha": baseline_sha,
                 "candidate_sha": candidate_sha},
                default=str,
            ),
            encoding="utf-8",
        )


def test_no_versions_are_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_baseline_the_candidate_builds_on_is_silent(tmp_path: Path) -> None:
    first, second, _ = _repo(tmp_path)
    _write(tmp_path, baseline_sha=first, candidate_sha=second)
    assert arm(tmp_path) == []


def test_a_baseline_that_is_the_candidate_is_silent(tmp_path: Path) -> None:
    first, _, _ = _repo(tmp_path)
    _write(tmp_path, baseline_sha=first, candidate_sha=first)
    assert arm(tmp_path) == []


def test_a_baseline_from_another_root_is_reported(tmp_path: Path) -> None:
    _, second, side = _repo(tmp_path)
    _write(tmp_path, baseline_sha=side, candidate_sha=second)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "not an ancestor" in rows[0]
    assert side in rows[0]


def test_the_other_direction_is_reported(tmp_path: Path) -> None:
    first, second, _ = _repo(tmp_path)
    _write(tmp_path, baseline_sha=second, candidate_sha=first)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "not an ancestor" in rows[0]


def test_an_abbreviated_pair_is_silent(tmp_path: Path) -> None:
    first, second, _ = _repo(tmp_path)
    _write(tmp_path, baseline_sha=first[:8], candidate_sha=second[:8])
    assert arm(tmp_path) == []


def test_an_unresolvable_baseline_is_out_of_scope(tmp_path: Path) -> None:
    _, second, _ = _repo(tmp_path)
    _write(tmp_path, baseline_sha="0" * 40, candidate_sha=second)
    assert arm(tmp_path) == []


def test_an_unresolvable_candidate_is_out_of_scope(tmp_path: Path) -> None:
    first, _, _ = _repo(tmp_path)
    _write(tmp_path, baseline_sha=first, candidate_sha="not-a-sha")
    assert arm(tmp_path) == []


def test_a_root_that_is_not_a_repository_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, baseline_sha="a" * 40, candidate_sha="b" * 40)
    assert arm(tmp_path) == []


def test_a_baseline_that_is_not_a_string_is_out_of_scope(tmp_path: Path) -> None:
    first, second, _ = _repo(tmp_path)
    _write(tmp_path, baseline_sha=11659, candidate_sha=second)
    assert arm(tmp_path) == []


def test_a_missing_baseline_is_out_of_scope(tmp_path: Path) -> None:
    _, second, _ = _repo(tmp_path)
    _write(tmp_path, baseline_sha=None, candidate_sha=second)
    assert arm(tmp_path) == []


def test_an_empty_baseline_is_out_of_scope(tmp_path: Path) -> None:
    _, second, _ = _repo(tmp_path)
    _write(tmp_path, baseline_sha="", candidate_sha=second)
    assert arm(tmp_path) == []


def test_a_bundle_without_a_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _repo(tmp_path)
    _write(tmp_path, manifest=False)
    assert arm(tmp_path) == []


def test_a_manifest_that_is_not_json_is_out_of_scope(tmp_path: Path) -> None:
    _repo(tmp_path)
    d = tmp_path / "benchmarks" / "results" / "versions" / "v005"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_empty_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _repo(tmp_path)
    d = tmp_path / "benchmarks" / "results" / "versions" / "v006"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("{}", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_bundle_is_read_separately(tmp_path: Path) -> None:
    first, second, side = _repo(tmp_path)
    _write(tmp_path, bundle="v001", baseline_sha=first, candidate_sha=second)
    _write(tmp_path, bundle="v002", baseline_sha=side, candidate_sha=second)
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "v002" in rows[0]


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_baseline_is_a_commit_its_candidate_builds_on_unbound(root)" in text
    assert "bad_version_baseline_is_a_commit_its_candidate_builds_on" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a bundle divides a candidate by a baseline it does not build on" in text

"""Tests for the gate round measures its base arm."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_round_measures_the_base_it_branched_from_unbound as arm  # noqa: E402


def _archive(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t",
         "commit", "-q", "--allow-empty", "-m", "base"],
        check=True,
    )
    return tmp_path


def _head(root: Path) -> str:
    return subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()


def _round(root: Path, name: str, verdict=None, measured=None) -> None:
    folder = root / "benchmarks" / "results" / "gates" / name
    folder.mkdir(parents=True, exist_ok=True)
    if verdict is not None:
        (folder / "gate.json").write_text(json.dumps(verdict), encoding="utf-8")
    if measured is not None:
        (folder / "comparison.json").write_text(json.dumps(measured), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_an_archive_without_a_gates_directory_is_silent(tmp_path: Path) -> None:
    (tmp_path / "benchmarks" / "results").mkdir(parents=True)
    assert arm(tmp_path) == []


def test_a_round_outside_a_repository_is_silent(tmp_path: Path) -> None:
    sha = "0123456789abcdef0123456789abcdef01234567"
    _round(tmp_path, "073615", {"base_sha": sha}, {"baseline": {"sha": sha}})
    assert arm(tmp_path) == []


def test_a_matching_base_and_baseline_is_silent(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    sha = _head(root)
    _round(root, "073615", {"base_sha": sha}, {"baseline": {"sha": sha}})
    assert arm(root) == []


def test_a_short_base_that_prefixes_the_baseline_is_silent(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    sha = _head(root)
    _round(root, "073615", {"base_sha": sha[:8]}, {"baseline": {"sha": sha}})
    assert arm(root) == []


def test_a_baseline_the_base_contradicts_is_reported(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    sha = _head(root)
    other = "0123456789abcdef0123456789abcdef01234567"
    _round(root, "073615", {"base_sha": sha}, {"baseline": {"sha": other}})
    bad = arm(root)
    # The contradiction is reported, and so is the absent commit: it is named by a
    # citation no reader can open, which is this arm's other half.
    assert len(bad) == 2
    assert "did not start from" in bad[0]
    assert "073615" in bad[0]
    assert "no reader" in bad[1]


def test_a_baseline_commit_this_clone_lacks_is_reported(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    other = "0123456789abcdef0123456789abcdef01234567"
    _round(root, "073615", {}, {"baseline": {"sha": other}, "candidate": {"sha": _head(root)}})
    bad = arm(root)
    assert len(bad) == 1
    assert "no reader" in bad[0]
    assert "baseline" in bad[0]


def test_a_candidate_commit_this_clone_lacks_is_reported(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    other = "0123456789abcdef0123456789abcdef01234567"
    _round(root, "073615", {}, {"baseline": {"sha": _head(root)}, "candidate": {"commit": other}})
    bad = arm(root)
    assert len(bad) == 1
    assert "candidate" in bad[0]


def test_the_same_missing_commit_named_twice_is_reported_once_per_citation(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    other = "0123456789abcdef0123456789abcdef01234567"
    _round(root, "073615", {}, {"baseline": {"sha": other, "commit": other}})
    assert len(arm(root)) == 2


def test_a_gate_round_without_a_comparison_is_silent(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    _round(root, "073615", {"base_sha": _head(root)})
    assert arm(root) == []


def test_a_baseline_without_a_sha_is_silent(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    _round(root, "073615", {"base_sha": _head(root)}, {"baseline": {"branch": "prerelease"}})
    assert arm(root) == []


def test_a_citation_that_is_not_an_object_name_is_silent(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    _round(root, "073615", {}, {"baseline": {"sha": "PENDING"}, "candidate": {"sha": "HEAD"}})
    assert arm(root) == []


def test_a_no_gate_round_is_not_judged(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    folder = root / "benchmarks" / "results" / "gates" / "073615"
    folder.mkdir(parents=True)
    (folder / "no_gate.json").write_text(json.dumps({"kind": "no_gate", "base_sha": "0123456"}),
                                         encoding="utf-8")
    (folder / "comparison.json").write_text(
        json.dumps({"baseline": {"sha": _head(root)}}), encoding="utf-8")
    assert arm(root) == []


def test_an_unreadable_measurement_is_ignored(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    folder = root / "benchmarks" / "results" / "gates" / "073615"
    folder.mkdir(parents=True)
    (folder / "gate.json").write_text(json.dumps({"base_sha": _head(root)}), encoding="utf-8")
    (folder / "comparison.json").write_text("{not json", encoding="utf-8")
    assert arm(root) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_gate_round_measures_the_base_it_branched_from_unbound(root)" in text
    assert "bad_gate_round_measures_the_base_it_branched_from" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a gate round does not measure the base it branched from" in text

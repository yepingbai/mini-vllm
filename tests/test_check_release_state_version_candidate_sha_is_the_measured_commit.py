"""Tests for the candidate-commit chain arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _version_candidate_sha_is_the_measured_commit_unbound as arm,
)


def _write(root: Path, entries, rows: dict[str, dict], manifests: dict[str, dict]) -> None:
    v = root / "benchmarks" / "results" / "versions"
    v.mkdir(parents=True, exist_ok=True)
    (v / "index.json").write_text(json.dumps({"versions": entries}), encoding="utf-8")
    for name, manifest in manifests.items():
        (v / name).mkdir(parents=True, exist_ok=True)
        (v / name / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    led = root / "benchmarks" / "ledger"
    led.mkdir(parents=True, exist_ok=True)
    for name, row in rows.items():
        (led / f"{name}.json").write_text(json.dumps(row), encoding="utf-8")


def _entry(name="v011", run="033005", sha="324e09d6"):
    return {"version": name, "run_id": run, "candidate_sha": sha}


def _leaf(sha="324e09d6"):
    return {"candidate_sha": sha}


def test_no_index_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_consistent_chain_is_silent(tmp_path: Path) -> None:
    _write(tmp_path, [_entry()],
           {"033005": {"candidate": {"sha": "324e09d64f1b"}}},
           {"v011": _leaf()})
    assert arm(tmp_path) == []


def test_a_manifest_that_names_another_commit_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_entry()],
           {"033005": {"candidate": {"sha": "324e09d64f1b"}}},
           {"v011": _leaf("deadbeef")})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "manifest.json" in rows[0]


def test_a_measured_commit_that_does_not_match_is_reported(tmp_path: Path) -> None:
    _write(tmp_path, [_entry()],
           {"033005": {"candidate": {"sha": "fffffffff"}}},
           {"v011": _leaf()})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "measured" in rows[0]


def test_both_links_are_reported_separately(tmp_path: Path) -> None:
    _write(tmp_path, [_entry()],
           {"033005": {"candidate": {"sha": "fffffffff"}}},
           {"v011": _leaf("deadbeef")})
    assert len(arm(tmp_path)) == 2


def test_an_entry_without_a_sha_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [{"version": "v011", "run_id": "033005"}],
           {"033005": {"candidate": {"sha": "324e09d6"}}},
           {"v011": _leaf()})
    assert arm(tmp_path) == []


def test_an_entry_without_a_run_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [{"version": "v011", "candidate_sha": "324e09d6"}],
           {}, {"v011": _leaf()})
    assert arm(tmp_path) == []


def test_a_row_without_a_candidate_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_entry()], {"033005": {}}, {"v011": _leaf()})
    assert arm(tmp_path) == []


def test_a_row_without_a_sha_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_entry()], {"033005": {"candidate": {}}}, {"v011": _leaf()})
    assert arm(tmp_path) == []


def test_a_missing_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_entry()], {"033005": {"candidate": {"sha": "324e09d6"}}}, {})
    assert arm(tmp_path) == []


def test_a_missing_row_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_entry()], {}, {"v011": _leaf()})
    assert arm(tmp_path) == []


def test_an_unreadable_manifest_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_entry()], {"033005": {"candidate": {"sha": "324e09d6"}}}, {"v011": _leaf()})
    (tmp_path / "benchmarks" / "results" / "versions" / "v011" / "manifest.json").write_text(
        "{", encoding="utf-8"
    )
    assert arm(tmp_path) == []


def test_an_unreadable_row_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, [_entry()], {"033005": {"candidate": {"sha": "324e09d6"}}}, {"v011": _leaf()})
    (tmp_path / "benchmarks" / "ledger" / "033005.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_non_dict_entry_is_out_of_scope(tmp_path: Path) -> None:
    _write(tmp_path, ["junk"], {}, {})
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_version_candidate_sha_is_the_measured_commit_unbound(root)" in text
    assert "bad_version_candidate_sha_is_the_measured_commit" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "a version's published commit is not the commit its round measured" in text

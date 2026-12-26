"""Tests for the accuracy-receipt-names-archived-artifacts arm."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import (  # noqa: E402
    _accuracy_receipt_names_artifacts_the_archive_holds_unbound as arm,
)

GOLDEN = b'{"cases": []}\n'


def _repo(tmp_path: Path) -> str:
    """A clone with one commit, so a receipt can name something it holds."""
    run = lambda *a: subprocess.run(  # noqa: E731
        a, cwd=tmp_path, check=True, capture_output=True, text=True
    )
    run("git", "init", "-q")
    run("git", "config", "user.email", "t@example.com")
    run("git", "config", "user.name", "t")
    (tmp_path / "README").write_text("seed\n", encoding="utf-8")
    run("git", "add", "-A")
    run("git", "commit", "-q", "-m", "seed")
    return run("git", "rev-parse", "HEAD").stdout.strip()


def _golden(root: Path) -> str:
    path = root / "benchmarks" / "golden" / "golden.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(GOLDEN)
    return hashlib.sha256(GOLDEN).hexdigest()


def _row(root: Path, run: str, accuracy) -> None:
    ledger = root / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / f"{run}.json").write_text(
        json.dumps({"run_id": run, "accuracy": accuracy}), encoding="utf-8"
    )


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_row_without_an_accuracy_block_is_silent(tmp_path: Path) -> None:
    _golden(tmp_path)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "185840.json").write_text('{"run_id": "185840"}', encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_null_receipt_is_silence_not_disagreement(tmp_path: Path) -> None:
    _golden(tmp_path)
    _row(tmp_path, "185840", {"git_commit": None, "golden_sha256": None})
    assert arm(tmp_path) == []


def test_an_empty_receipt_string_is_silence(tmp_path: Path) -> None:
    _golden(tmp_path)
    _row(tmp_path, "185840", {"git_commit": "", "golden_sha256": "  "})
    assert arm(tmp_path) == []


def test_a_receipt_naming_a_commit_the_clone_holds_is_silent(tmp_path: Path) -> None:
    head = _repo(tmp_path)
    digest = _golden(tmp_path)
    _row(tmp_path, "185840", {"git_commit": head, "golden_sha256": digest})
    assert arm(tmp_path) == []


def test_a_commit_the_clone_cannot_open_is_one_finding(tmp_path: Path) -> None:
    _repo(tmp_path)
    _golden(tmp_path)
    _row(tmp_path, "185840", {"git_commit": "0" * 40})
    found = arm(tmp_path)
    assert len(found) == 1
    assert "which this clone cannot open" in found[0]
    assert "185840" in found[0]


def test_a_word_marker_names_no_object_to_look_for(tmp_path: Path) -> None:
    _repo(tmp_path)
    _golden(tmp_path)
    _row(tmp_path, "160133", {"git_commit": "PENDING"})
    assert arm(tmp_path) == []


def test_a_golden_digest_that_matches_is_silent(tmp_path: Path) -> None:
    digest = _golden(tmp_path)
    _row(tmp_path, "185840", {"golden_sha256": digest})
    assert arm(tmp_path) == []


def test_a_golden_digest_the_tree_no_longer_hashes_to_is_one_finding(
    tmp_path: Path,
) -> None:
    digest = _golden(tmp_path)
    _row(tmp_path, "185840", {"golden_sha256": "a" * 64})
    found = arm(tmp_path)
    assert len(found) == 1
    assert "golden set" in found[0]
    assert "a" * 64 in found[0]
    assert digest in found[0]


def test_no_golden_file_means_there_is_nothing_to_compare(tmp_path: Path) -> None:
    _row(tmp_path, "185840", {"golden_sha256": "a" * 64})
    assert arm(tmp_path) == []


def test_a_non_string_golden_digest_is_silence(tmp_path: Path) -> None:
    _golden(tmp_path)
    _row(tmp_path, "185840", {"golden_sha256": 654})
    assert arm(tmp_path) == []


def test_a_list_shaped_ledger_file_is_not_a_row(tmp_path: Path) -> None:
    _golden(tmp_path)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "185840.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_broken_row_is_not_judged(tmp_path: Path) -> None:
    _golden(tmp_path)
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "185840.json").write_text("{not json", encoding="utf-8")
    assert arm(tmp_path) == []


def test_one_finding_beside_clean_rows_is_one(tmp_path: Path) -> None:
    head = _repo(tmp_path)
    digest = _golden(tmp_path)
    _row(tmp_path, "185840", {"git_commit": head, "golden_sha256": digest})
    _row(tmp_path, "185900", {"git_commit": "f" * 40, "golden_sha256": digest})
    _row(tmp_path, "185901", {"git_commit": head, "golden_sha256": digest})
    assert len(arm(tmp_path)) == 1


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_accuracy_receipt_names_artifacts_the_archive_holds_unbound(root)" in text
    assert "bad_accuracy_receipt_names_artifacts_the_archive_holds" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert (
        "a round's accuracy receipt names an artifact the archive does not hold"
        in text
    )

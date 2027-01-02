"""A record's timed_path_proof must be the lines of proof it claims."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _timed_path_proof_says_what_it_checked_unbound,
)


def build(tmp_path: Path, docs: dict[str, object]) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates"
    for rel, doc in docs.items():
        path = gates / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, doc: object) -> list[str]:
    return _timed_path_proof_says_what_it_checked_unbound(
        build(tmp_path, {"205334/no_gate.json": doc})
    )


def test_a_stated_proof_is_clean(tmp_path: Path) -> None:
    doc = {"timed_path_proof": "`git diff --stat` prints no line under mini_vllm/."}
    assert one(tmp_path, doc) == []


def test_a_list_of_stated_lines_is_clean(tmp_path: Path) -> None:
    doc = {"timed_path_proof": ["a", "b"]}
    assert one(tmp_path, doc) == []


def test_an_empty_string_proof_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"timed_path_proof": "   "})
    assert "205334" in finding
    assert "says nothing" in finding


def test_an_empty_list_line_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"timed_path_proof": ["a", "  "]})) == 1


def test_a_non_string_line_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"timed_path_proof": [3]})) == 1


def test_a_repeated_line_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"timed_path_proof": ["same line", "same line"]})
    assert "twice" in finding


def test_whitespace_does_not_hide_a_repeat(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"timed_path_proof": [" same ", "same"]})) == 1


def test_a_single_entry_list_is_read(tmp_path: Path) -> None:
    assert one(tmp_path, {"timed_path_proof": ["only line"]}) == []


def test_a_missing_key_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"timed_path_untouched": True}) == []


def test_a_structured_proof_is_not_judged(tmp_path: Path) -> None:
    doc = {"timed_path_proof": {"landed_change": "x", "proof": ["y"]}}
    assert one(tmp_path, doc) == []


def test_a_ledger_row_is_read_too(tmp_path: Path) -> None:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "205334.json").write_text(
        json.dumps({"timed_path_proof": ""}), encoding="utf-8"
    )
    findings = _timed_path_proof_says_what_it_checked_unbound(tmp_path)
    assert len(findings) == 1
    assert findings[0].startswith("ledger/205334.json: ")


def test_a_missing_archive_is_clean(tmp_path: Path) -> None:
    assert _timed_path_proof_says_what_it_checked_unbound(tmp_path) == []


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _timed_path_proof_says_what_it_checked_unbound(root) == []

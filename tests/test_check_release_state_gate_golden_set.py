"""Tests for the gate golden-set arm."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _gate_golden_set_unbound as arm  # noqa: E402


GOLDEN = '{"cases": ["a", "b"]}\n'


def _golden(root: Path, text: str = GOLDEN) -> str:
    target = root / "benchmarks" / "golden" / "golden.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return hashlib.sha256(text.encode()).hexdigest()


def _gate(root: Path, run: str, accuracy=None) -> Path:
    gate = root / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    document = {"run_id": run}
    if accuracy is not None:
        document["accuracy"] = accuracy
    (gate / "comparison.json").write_text(json.dumps(document), encoding="utf-8")
    return root


def test_no_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_no_golden_file_is_silent(tmp_path: Path) -> None:
    _gate(tmp_path, "165005", {"golden_sha256": "a" * 64})
    assert arm(tmp_path) == []


def test_the_recorded_digest_of_the_tree_is_silent(tmp_path: Path) -> None:
    digest = _golden(tmp_path)
    _gate(tmp_path, "165005", {"golden_sha256": digest})
    assert arm(tmp_path) == []


def test_a_stale_digest_is_reported(tmp_path: Path) -> None:
    _golden(tmp_path)
    _gate(tmp_path, "165005", {"golden_sha256": "b" * 64})
    rows = arm(tmp_path)
    assert len(rows) == 1
    assert "gates/165005/comparison.json" in rows[0]
    assert "b" * 64 in rows[0]


def test_the_row_states_the_tree_digest(tmp_path: Path) -> None:
    digest = _golden(tmp_path)
    _gate(tmp_path, "165005", {"golden_sha256": "c" * 64})
    assert digest in arm(tmp_path)[0]


def test_an_edited_golden_file_reds_the_old_gate(tmp_path: Path) -> None:
    digest = _golden(tmp_path)
    _gate(tmp_path, "165005", {"golden_sha256": digest})
    assert arm(tmp_path) == []
    _golden(tmp_path, '{"cases": ["a", "b", "c"]}\n')
    assert len(arm(tmp_path)) == 1


def test_an_absent_digest_is_silent(tmp_path: Path) -> None:
    _golden(tmp_path)
    _gate(tmp_path, "165005", {"golden_sha256": None})
    assert arm(tmp_path) == []


def test_a_non_string_digest_is_silent(tmp_path: Path) -> None:
    _golden(tmp_path)
    _gate(tmp_path, "165005", {"golden_sha256": 7})
    assert arm(tmp_path) == []


def test_a_missing_accuracy_block_is_silent(tmp_path: Path) -> None:
    _golden(tmp_path)
    _gate(tmp_path, "165005", None)
    assert arm(tmp_path) == []


def test_a_non_mapping_accuracy_block_is_silent(tmp_path: Path) -> None:
    _golden(tmp_path)
    _gate(tmp_path, "165005", ["a" * 64])
    assert arm(tmp_path) == []


def test_a_non_mapping_document_is_silent(tmp_path: Path) -> None:
    _golden(tmp_path)
    gate = tmp_path / "benchmarks" / "results" / "gates" / "165005"
    gate.mkdir(parents=True)
    (gate / "comparison.json").write_text(json.dumps([1]), encoding="utf-8")
    assert arm(tmp_path) == []


def test_an_unreadable_gate_is_silent(tmp_path: Path) -> None:
    _golden(tmp_path)
    gate = tmp_path / "benchmarks" / "results" / "gates" / "165005"
    gate.mkdir(parents=True)
    (gate / "comparison.json").write_text("{bad", encoding="utf-8")
    assert arm(tmp_path) == []


def test_each_offending_gate_gets_its_own_row(tmp_path: Path) -> None:
    digest = _golden(tmp_path)
    _gate(tmp_path, "111111", {"golden_sha256": digest})
    _gate(tmp_path, "222222", {"golden_sha256": "d" * 64})
    _gate(tmp_path, "333333", {"golden_sha256": "e" * 64})
    rows = arm(tmp_path)
    assert len(rows) == 2
    assert rows[0].startswith("gates/222222/comparison.json")
    assert rows[1].startswith("gates/333333/comparison.json")


def test_the_same_digest_twice_is_silent(tmp_path: Path) -> None:
    digest = _golden(tmp_path)
    _gate(tmp_path, "111111", {"golden_sha256": digest})
    _gate(tmp_path, "222222", {"golden_sha256": digest})
    assert arm(tmp_path) == []


def test_an_empty_golden_file_still_has_a_digest(tmp_path: Path) -> None:
    digest = _golden(tmp_path, "")
    _gate(tmp_path, "165005", {"golden_sha256": digest})
    assert arm(tmp_path) == []

"""Tests for the rejected-ids-are-filings arm."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_release_state import _decision_rejections_are_filings_of_its_round_unbound as arm  # noqa: E402


def _decision(root: Path, run: str, payload) -> None:
    folder = root / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "proposals_decision.json").write_text(json.dumps(payload), encoding="utf-8")


def test_an_empty_archive_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_decision_with_no_rejected_list_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "174156", {"filed": ["174156-p1"]})
    assert arm(tmp_path) == []


def test_a_decision_with_no_filed_list_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "174156", {"rejected": [{"id": "174156-p9"}]})
    assert arm(tmp_path) == []


def test_an_empty_filed_list_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "174156", {"filed": [], "rejected": [{"id": "174156-p9"}]})
    assert arm(tmp_path) == []


def test_a_clean_decision_is_silent(tmp_path: Path) -> None:
    _decision(tmp_path, "174156", {
        "filed": ["174156-p1", "174156-p2", "174156-p3"],
        "rejected": [{"id": "174156-p2"}, {"id": "174156-p3"}]})
    assert arm(tmp_path) == []


def test_a_rejected_id_never_filed_is_one_finding(tmp_path: Path) -> None:
    _decision(tmp_path, "174156", {
        "filed": ["174156-p1"], "rejected": [{"id": "174156-p9"}]})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "never filed" in bad[0] and "174156" in bad[0]


def test_a_rejected_id_named_twice_is_one_finding(tmp_path: Path) -> None:
    _decision(tmp_path, "174156", {
        "filed": ["174156-p1", "174156-p2"],
        "rejected": [{"id": "174156-p2"}, {"id": "174156-p2"}]})
    bad = arm(tmp_path)
    assert len(bad) == 1 and "more than once" in bad[0]


def test_an_entry_without_an_id_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "174156", {"filed": ["174156-p1"], "rejected": [{"reason": "x"}]})
    assert arm(tmp_path) == []


def test_an_entry_that_is_not_an_object_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "174156", {"filed": ["174156-p1"], "rejected": ["174156-p2"]})
    assert arm(tmp_path) == []


def test_a_blank_id_is_ignored(tmp_path: Path) -> None:
    _decision(tmp_path, "174156", {"filed": ["174156-p1"], "rejected": [{"id": "   "}]})
    assert arm(tmp_path) == []


def test_one_finding_beside_a_clean_decision_is_one(tmp_path: Path) -> None:
    _decision(tmp_path, "174156", {"filed": ["174156-p1", "174156-p2"],
                                   "rejected": [{"id": "174156-p2"}]})
    _decision(tmp_path, "174200", {"filed": ["174200-p1"], "rejected": [{"id": "174200-p9"}]})
    _decision(tmp_path, "174300", {"filed": ["174300-p1", "174300-p2"],
                                  "rejected": [{"id": "174300-p2"}]})
    assert len(arm(tmp_path)) == 1


def test_a_list_shaped_record_is_refused_by_the_reader(tmp_path: Path) -> None:
    folder = tmp_path / "benchmarks" / "results" / "gates" / "174156"
    folder.mkdir(parents=True)
    (folder / "proposals_decision.json").write_text("[]", encoding="utf-8")
    assert arm(tmp_path) == []


def test_the_reader_is_wired_and_the_archive_is_green() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "_decision_rejections_are_filings_of_its_round_unbound(root)" in text
    assert "bad_decision_rejections_are_filings_of_its_round" in text
    assert arm(root) == []


def test_the_armed_entry_names_the_failure() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "scripts" / "check_release_state.py").read_text(encoding="utf-8")
    assert "rejects a proposal its round never filed" in text

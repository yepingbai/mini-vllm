"""Tests for the title-echo arm: an approval cites the title the filing gave it."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_approval_cites_the_title_the_proposal_filed_unbound

TITLE = "a round runs the slice it filed"


def write_round(root: Path, run_id: str, decision: object, filing: object) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    if decision is not None:
        (gates / "proposals_decision.json").write_text(json.dumps(decision), encoding="utf-8")
    if filing is not None:
        (gates / "proposals.json").write_text(json.dumps(filing), encoding="utf-8")


def decision_for(title: object, cited_id: object = "140910-p1") -> dict:
    approved: dict = {}
    if cited_id is not None:
        approved["id"] = cited_id
    if title is not None:
        approved["title"] = title
    return {"approved": approved, "approved_proposal": cited_id}


def filing_for(title: object, entry_id: str = "140910-p1") -> dict:
    entry: dict = {"id": entry_id}
    if title is not None:
        entry["title"] = title
    return {"proposals": [entry]}


def test_a_title_that_matches_the_filing_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "140910", decision_for(TITLE), filing_for(TITLE))
    assert arm(tmp_path) == []


def test_a_title_that_differs_from_the_filing_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "140910", decision_for("a different title"), filing_for(TITLE))
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "140910" in bad[0]
    assert "a different title" in bad[0]


def test_the_reported_message_quotes_the_filed_title(tmp_path: Path) -> None:
    write_round(tmp_path, "140910", decision_for("other"), filing_for(TITLE))
    assert TITLE in arm(tmp_path)[0]


def test_a_cited_id_the_filing_does_not_hold_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "140910", decision_for("other"), filing_for(TITLE, entry_id="140910-p2"))
    assert arm(tmp_path) == []


def test_a_decision_without_approved_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "140910", {"approved_proposal": "140910-p1"}, filing_for(TITLE))
    assert arm(tmp_path) == []


def test_an_approved_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "140910", {"approved": "140910-p1"}, filing_for(TITLE))
    assert arm(tmp_path) == []


def test_an_approval_without_a_title_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "140910", decision_for(None), filing_for(TITLE))
    assert arm(tmp_path) == []


def test_an_approval_without_an_id_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "140910", decision_for("other", cited_id=None), filing_for(TITLE))
    assert arm(tmp_path) == []


def test_a_filed_entry_without_a_title_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "140910", decision_for("other"), filing_for(None))
    assert arm(tmp_path) == []


def test_a_missing_filing_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "140910", decision_for("other"), None)
    assert arm(tmp_path) == []


def test_a_filing_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "140910", decision_for("other"), [])
    assert arm(tmp_path) == []


def test_a_filing_without_entries_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "140910", decision_for("other"), {"proposals": None})
    assert arm(tmp_path) == []


def test_a_decision_that_does_not_parse_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "140910"
    gates.mkdir(parents=True)
    (gates / "proposals_decision.json").write_text("{", encoding="utf-8")
    (gates / "proposals.json").write_text(json.dumps(filing_for(TITLE)), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_missing_decision_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "140910", None, filing_for(TITLE))
    assert arm(tmp_path) == []


def test_one_bad_round_does_not_hide_the_next(tmp_path: Path) -> None:
    write_round(tmp_path, "140910", decision_for("other"), filing_for(TITLE))
    write_round(tmp_path, "140911", decision_for(TITLE), filing_for(TITLE))
    write_round(tmp_path, "140912", decision_for("other"), filing_for(TITLE))
    assert len(arm(tmp_path)) == 2


def test_an_empty_title_in_the_filing_is_a_mismatch(tmp_path: Path) -> None:
    write_round(tmp_path, "140910", decision_for(TITLE), filing_for(""))
    assert len(arm(tmp_path)) == 1


def test_a_matching_title_on_the_second_entry_is_silent(tmp_path: Path) -> None:
    filing = {"proposals": [{"id": "140910-p2", "title": "second"}, {"id": "140910-p1", "title": TITLE}]}
    write_round(tmp_path, "140910", decision_for(TITLE), filing)
    assert arm(tmp_path) == []

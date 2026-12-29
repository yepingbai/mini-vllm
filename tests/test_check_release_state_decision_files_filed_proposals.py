"""Tests for the filing-coverage arm: a decision lists every proposal its round filed."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state as crs  # noqa: E402

arm = crs._a_decision_files_every_proposal_its_round_filed_unbound


def write_round(root: Path, run_id: str, filed: object, proposals: object) -> None:
    gates = root / "benchmarks" / "results" / "gates" / run_id
    gates.mkdir(parents=True, exist_ok=True)
    if filed is not None:
        doc = filed if isinstance(filed, dict) else {"filed": filed}
        (gates / "proposals_decision.json").write_text(json.dumps(doc), encoding="utf-8")
    if proposals is not None:
        doc = proposals if isinstance(proposals, dict) else {"proposals": proposals}
        (gates / "proposals.json").write_text(json.dumps(doc), encoding="utf-8")


def entry(proposal_id: str) -> dict:
    return {"id": proposal_id, "title": "a round files what its lanes handed over"}


def test_a_listed_proposal_is_silent(tmp_path: Path) -> None:
    write_round(tmp_path, "143420", ["143420-p1"], [entry("143420-p1")])
    assert arm(tmp_path) == []


def test_an_unlisted_proposal_is_reported(tmp_path: Path) -> None:
    write_round(tmp_path, "143420", ["143420-p1"], [entry("143420-p1"), entry("143420-p2")])
    bad = arm(tmp_path)
    assert len(bad) == 1
    assert "143420-p2" in bad[0]


def test_the_message_names_the_round(tmp_path: Path) -> None:
    write_round(tmp_path, "143420", ["143420-p1"], [entry("143420-p2")])
    assert "143420" in arm(tmp_path)[0]


def test_two_unlisted_proposals_are_two_findings(tmp_path: Path) -> None:
    write_round(
        tmp_path,
        "143420",
        ["143420-p1"],
        [entry("143420-p1"), entry("143420-p2"), entry("143420-p3")],
    )
    assert len(arm(tmp_path)) == 2


def test_a_round_without_a_decision_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "143420", None, [entry("143420-p1")])
    assert arm(tmp_path) == []


def test_a_round_without_a_filing_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "143420", ["143420-p1"], None)
    assert arm(tmp_path) == []


def test_a_decision_without_a_filed_list_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "143420", {"approved": {}}, [entry("143420-p1")])
    assert arm(tmp_path) == []


def test_a_filed_list_that_is_not_a_list_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "143420", {"filed": "143420-p1"}, [entry("143420-p1")])
    assert arm(tmp_path) == []


def test_a_proposals_block_that_is_not_a_list_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "143420", ["143420-p1"], {"proposals": None})
    assert arm(tmp_path) == []


def test_a_proposal_without_an_id_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "143420", ["143420-p1"], [{"title": "no id"}, entry("143420-p1")])
    assert arm(tmp_path) == []


def test_a_proposal_entry_that_is_not_an_object_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "143420", ["143420-p1"], ["143420-p1", entry("143420-p1")])
    assert arm(tmp_path) == []


def test_a_decision_that_does_not_parse_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "143420"
    gates.mkdir(parents=True)
    (gates / "proposals_decision.json").write_text("{", encoding="utf-8")
    (gates / "proposals.json").write_text(json.dumps({"proposals": [entry("143420-p1")]}), encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_filing_that_does_not_parse_is_skipped(tmp_path: Path) -> None:
    gates = tmp_path / "benchmarks" / "results" / "gates" / "143420"
    gates.mkdir(parents=True)
    (gates / "proposals_decision.json").write_text(json.dumps({"filed": ["143420-p1"]}), encoding="utf-8")
    (gates / "proposals.json").write_text("{", encoding="utf-8")
    assert arm(tmp_path) == []


def test_a_missing_gates_directory_is_silent(tmp_path: Path) -> None:
    assert arm(tmp_path) == []


def test_a_grandfathered_round_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "134302", ["134302-p1"], [entry("134302-p2")])
    assert arm(tmp_path) == []


def test_an_empty_filed_list_reports_a_filed_proposal(tmp_path: Path) -> None:
    write_round(tmp_path, "143420", [], [entry("143420-p1")])
    assert len(arm(tmp_path)) == 1


def test_an_empty_id_in_the_filing_is_skipped(tmp_path: Path) -> None:
    write_round(tmp_path, "143420", ["143420-p1"], [entry("")])
    assert arm(tmp_path) == []


def test_a_bad_round_does_not_hide_the_next(tmp_path: Path) -> None:
    write_round(tmp_path, "143420", ["143420-p1"], [entry("143420-p1")])
    write_round(tmp_path, "143421", ["143421-p1"], [entry("143421-p2")])
    write_round(tmp_path, "143422", [], [entry("143422-p1")])
    assert len(arm(tmp_path)) == 2

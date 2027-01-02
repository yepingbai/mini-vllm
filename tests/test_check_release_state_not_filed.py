"""A round's not_filed list must name distinct things it did not file."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _not_filed_names_what_the_round_left_out_unbound,
)


def build(tmp_path: Path, docs: dict[str, object]) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates"
    for rel, doc in docs.items():
        path = gates / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, doc: object) -> list[str]:
    return _not_filed_names_what_the_round_left_out_unbound(
        build(tmp_path, {"202428/proposals_decision.json": doc})
    )


def test_a_list_of_left_out_ids_is_clean(tmp_path: Path) -> None:
    doc = {"filed": ["202428-p1"],
           "not_filed": ["202428-p2", "202428-p3"]}
    assert one(tmp_path, doc) == []


def test_a_repeated_entry_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"not_filed": ["202428-p2", "202428-p2"]})
    assert "202428-p2" in finding
    assert "twice" in finding


def test_an_entry_that_is_also_filed_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"filed": ["202428-p1"], "not_filed": ["202428-p1"]})
    assert "files it as well" in finding


def test_an_entry_that_matches_a_registered_proposal_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {
        "proposals": [{"id": "202428-p1", "why": "x"}],
        "not_filed": ["202428-p1"],
    })
    assert "files it as well" in finding


def test_whitespace_does_not_hide_a_repeat(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"not_filed": ["  202428-p2 ", "202428-p2"]})) == 1


def test_whitespace_does_not_hide_a_filed_overlap(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"filed": [" 202428-p1"], "not_filed": ["202428-p1 "]})) == 1


def test_an_empty_list_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"filed": ["202428-p1"], "not_filed": []}) == []


def test_a_missing_key_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"filed": ["202428-p1"]}) == []


def test_a_non_list_value_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"not_filed": "202428-p2"}) == []


def test_a_non_string_entry_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"not_filed": [{"id": "202428-p2"}, "", 3]}) == []


def test_a_filed_list_of_non_strings_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"filed": [1, 2], "not_filed": ["202428-p2"]}) == []


def test_a_ledger_row_is_read_too(tmp_path: Path) -> None:
    ledger = tmp_path / "benchmarks" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "202428.json").write_text(
        json.dumps({"not_filed": ["202428-p2", "202428-p2"]}), encoding="utf-8"
    )
    findings = _not_filed_names_what_the_round_left_out_unbound(tmp_path)
    assert len(findings) == 1
    assert findings[0].startswith("ledger/202428.json: ")


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _not_filed_names_what_the_round_left_out_unbound(root) == []

"""A proposal that states a relation must state a non-empty string."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _proposal_relation_is_stated_unbound


def build(tmp_path: Path, rounds: dict[str, object]) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates"
    for rel, doc in rounds.items():
        path = gates / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, proposal: object) -> list[str]:
    return _proposal_relation_is_stated_unbound(
        build(tmp_path, {"160655/proposals.json": {"proposals": [proposal]}})
    )


def test_a_stated_relation_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, {"id": "160655-p1", "relation": "a.json 的 x -> b.json 的 y"}) == []


def test_an_empty_relation_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"id": "160655-p1", "relation": ""})
    assert "gates/160655/proposals.json proposal '160655-p1' states relation=''" in finding
    assert "names no pair" in finding


def test_a_whitespace_relation_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"id": "160655-p1", "relation": "   "})) == 1


def test_a_null_relation_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"id": "160655-p1", "relation": None})) == 1


def test_a_list_relation_is_flagged(tmp_path: Path) -> None:
    assert len(one(tmp_path, {"id": "160655-p1", "relation": ["a", "b"]})) == 1


def test_a_missing_relation_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"id": "160655-p1", "title": "no relation key"}) == []


def test_a_non_object_proposal_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, "160655-p1") == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"160655/proposals.json": [{"id": "p1", "relation": ""}]})
    assert _proposal_relation_is_stated_unbound(root) == []


def test_a_document_without_proposals_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"160655/proposals.json": {"cycle": "160655"}})
    assert _proposal_relation_is_stated_unbound(root) == []


def test_the_finding_names_the_round(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, {"id": "160655-p3", "relation": ""})
    assert finding.startswith("gates/160655/proposals.json")


def test_every_offending_proposal_is_reported(tmp_path: Path) -> None:
    root = build(
        tmp_path,
        {
            "160655/proposals.json": {
                "proposals": [
                    {"id": "p1", "relation": ""},
                    {"id": "p2", "relation": "a -> b"},
                ]
            },
            "154825/proposals.json": {"proposals": [{"id": "p3", "relation": None}]},
        },
    )
    assert len(_proposal_relation_is_stated_unbound(root)) == 2


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _proposal_relation_is_stated_unbound(root) == []

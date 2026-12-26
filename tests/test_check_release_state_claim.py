"""A record that states a claim must state a non-empty line."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _claim_is_a_stated_sentence_unbound


def build(tmp_path: Path, rounds: dict[str, object]) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates"
    for rel, doc in rounds.items():
        path = gates / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_stated_claim_is_clean(tmp_path: Path) -> None:
    root = build(tmp_path, {"182836/proposals.json": {"claim": "b8 吞吐提高 3%"}})
    assert _claim_is_a_stated_sentence_unbound(root) == []


def test_an_empty_claim_is_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, {"182836/proposals.json": {"claim": ""}})
    (finding,) = _claim_is_a_stated_sentence_unbound(root)
    assert "gates/182836/proposals.json states claim=''" in finding
    assert "asserts nothing" in finding


def test_a_whitespace_claim_is_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, {"182836/no_gate.json": {"claim": "   "}})
    assert len(_claim_is_a_stated_sentence_unbound(root)) == 1


def test_a_null_claim_is_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, {"182836/no_gate.json": {"claim": None}})
    assert len(_claim_is_a_stated_sentence_unbound(root)) == 1


def test_a_claim_on_a_nested_object_is_read(tmp_path: Path) -> None:
    root = build(
        tmp_path,
        {"182836/no_gate.json": {"gate_inert_proof": {"claim": ""}}},
    )
    assert len(_claim_is_a_stated_sentence_unbound(root)) == 1


def test_a_claim_on_a_proposal_is_read(tmp_path: Path) -> None:
    root = build(
        tmp_path,
        {"182836/proposals.json": {"proposals": [{"id": "p1", "claim": ""}]}},
    )
    assert len(_claim_is_a_stated_sentence_unbound(root)) == 1


def test_a_record_without_a_claim_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"182836/no_gate.json": {"decision": "rejected"}})
    assert _claim_is_a_stated_sentence_unbound(root) == []


def test_a_non_object_record_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"182836/no_gate.json": ["claim"]})
    assert _claim_is_a_stated_sentence_unbound(root) == []


def test_every_offending_record_is_reported(tmp_path: Path) -> None:
    root = build(
        tmp_path,
        {
            "182836/no_gate.json": {"claim": ""},
            "182836/proposals.json": {"proposals": [{"claim": None}]},
            "175256/no_gate.json": {"claim": "schema_version 只读臂"},
        },
    )
    assert len(_claim_is_a_stated_sentence_unbound(root)) == 2


def test_the_finding_names_the_round_and_file(tmp_path: Path) -> None:
    root = build(tmp_path, {"182836/timed_path_proof.json": {"claim": ""}})
    (finding,) = _claim_is_a_stated_sentence_unbound(root)
    assert finding.startswith("gates/182836/timed_path_proof.json")


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _claim_is_a_stated_sentence_unbound(root) == []

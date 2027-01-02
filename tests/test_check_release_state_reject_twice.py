"""A decision cannot reject the same proposal twice."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import (
    _no_decision_rejects_one_proposal_twice_unbound,
)


_MISSING: object = object()


def build(tmp_path: Path, payload: object, name: str = "130534") -> Path:
    path = (
        tmp_path
        / "benchmarks"
        / "results"
        / "gates"
        / name
        / "proposals_decision.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def one(tmp_path: Path, payload: object) -> list[str]:
    return _no_decision_rejects_one_proposal_twice_unbound(build(tmp_path, payload))


def decision(*rejected: object) -> dict[str, object]:
    return {
        "cycle": "130534",
        "filed": ["130534-p1", "130534-p2", "130534-p3"],
        "rejected": list(rejected),
    }


def entry(identifier: object = _MISSING) -> dict[str, object]:
    payload: dict[str, object] = {"reason": "no perf claim"}
    if identifier is not _MISSING:
        payload["id"] = identifier
    return payload


def test_distinct_rejections_are_clean(tmp_path: Path) -> None:
    assert one(tmp_path, decision(entry("130534-p1"), entry("130534-p2"))) == []


def test_one_rejection_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, decision(entry("130534-p4"))) == []


def test_no_rejections_is_clean(tmp_path: Path) -> None:
    assert one(tmp_path, decision()) == []


def test_the_same_id_twice_is_flagged(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, decision(entry("130534-p3"), entry("130534-p3")))
    assert "rejects '130534-p3' twice" in finding


def test_the_finding_names_the_round_it_lives_in(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, decision(entry("130534-p1"), entry("130534-p1")))
    assert finding.startswith("130534: ")


def test_the_finding_says_why_it_matters(tmp_path: Path) -> None:
    (finding,) = one(tmp_path, decision(entry("130534-p2"), entry("130534-p2")))
    assert "counts one proposal's refusal as two" in finding


def test_a_repeat_of_a_different_id_is_clean(tmp_path: Path) -> None:
    payload = decision(entry("130534-p1"), entry("130534-p2"), entry("130534-p3"))
    assert one(tmp_path, payload) == []


def test_an_entry_without_an_id_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, decision(entry(), entry())) == []


def test_an_empty_id_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, decision(entry(""), entry(""))) == []


def test_a_non_string_id_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, decision(entry(7), entry(7))) == []


def test_an_entry_that_is_not_a_dict_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, decision("130534-p1", "130534-p1")) == []


def test_a_decision_without_rejections_key_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"cycle": "130534", "filed": ["130534-p1"]}) == []


def test_a_rejected_value_that_is_not_a_list_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, {"cycle": "130534", "rejected": "130534-p1"}) == []


def test_a_list_shaped_document_is_not_judged(tmp_path: Path) -> None:
    assert one(tmp_path, [entry("130534-p1"), entry("130534-p1")]) == []


def test_a_tree_without_gates_is_clean(tmp_path: Path) -> None:
    assert _no_decision_rejects_one_proposal_twice_unbound(tmp_path) == []

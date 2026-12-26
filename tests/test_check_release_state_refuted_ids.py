"""A decision may only refute proposal ids its own round filed."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_release_state import _decision_refutes_only_what_it_filed_unbound


def build(tmp_path: Path, rounds: dict[str, object]) -> Path:
    gates = tmp_path / "benchmarks" / "results" / "gates"
    for rid, doc in rounds.items():
        path = gates / rid / "proposals_decision.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_a_refuted_id_the_round_filed_is_clean(tmp_path: Path) -> None:
    root = build(tmp_path, {"143506": {"filed": ["143506-p1", "143506-p2"], "refuted": ["143506-p2"]}})
    assert _decision_refutes_only_what_it_filed_unbound(root) == []


def test_an_unfiled_refuted_id_is_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, {"143506": {"filed": ["143506-p1"], "refuted": ["143506-p9"]}})
    (finding,) = _decision_refutes_only_what_it_filed_unbound(root)
    assert finding.startswith("gates/143506/proposals_decision.json refutes the proposal '143506-p9'")
    assert "does not carry" in finding


def test_one_unfiled_id_among_filed_ones_is_flagged(tmp_path: Path) -> None:
    root = build(tmp_path, {"143506": {"filed": ["143506-p1", "143506-p2"], "refuted": ["143506-p1", "143506-p7"]}})
    assert len(_decision_refutes_only_what_it_filed_unbound(root)) == 1


def test_an_empty_refuted_list_is_clean(tmp_path: Path) -> None:
    root = build(tmp_path, {"143506": {"filed": ["143506-p1"], "refuted": []}})
    assert _decision_refutes_only_what_it_filed_unbound(root) == []


def test_a_decision_without_refuted_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"143506": {"filed": ["143506-p1"]}})
    assert _decision_refutes_only_what_it_filed_unbound(root) == []


def test_a_decision_without_filed_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"143506": {"refuted": ["143506-p9"]}})
    assert _decision_refutes_only_what_it_filed_unbound(root) == []


def test_a_refuted_count_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"143506": {"filed": ["143506-p1"], "refuted": 3}})
    assert _decision_refutes_only_what_it_filed_unbound(root) == []


def test_a_filed_count_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"143506": {"filed": 2, "refuted": ["143506-p1"]}})
    assert _decision_refutes_only_what_it_filed_unbound(root) == []


def test_a_non_object_record_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"143506": ["143506-p1"]})
    assert _decision_refutes_only_what_it_filed_unbound(root) == []


def test_a_non_string_refuted_entry_is_not_judged(tmp_path: Path) -> None:
    root = build(tmp_path, {"143506": {"filed": ["143506-p1"], "refuted": [{"id": "143506-p9"}]}})
    assert _decision_refutes_only_what_it_filed_unbound(root) == []


def test_every_offending_round_is_reported(tmp_path: Path) -> None:
    root = build(
        tmp_path,
        {
            "143506": {"filed": ["143506-p1"], "refuted": ["143506-p8"]},
            "140604": {"filed": ["140604-p1"], "refuted": ["140604-p7"]},
        },
    )
    assert len(_decision_refutes_only_what_it_filed_unbound(root)) == 2


def test_the_archive_is_clean() -> None:
    root = Path(__file__).resolve().parent.parent
    assert _decision_refutes_only_what_it_filed_unbound(root) == []

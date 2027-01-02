"""A decision rejects the proposals its own directory filed."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_decision_rejects_only_what_its_filing_lists_unbound


def _round(tmp_path, run, filed_ids, rejected_ids):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(
        json.dumps(
            {"run_id": run, "proposals": [{"id": i, "lane": "readonly", "binds": 9, "breaks": 0} for i in filed_ids]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (gate / "proposals_decision.json").write_text(
        json.dumps(
            {
                "run_id": run,
                "schema_version": 1,
                "filed": list(filed_ids),
                "approved": {},
                "rejected": [{"id": i, "reason": "not taken"} for i in rejected_ids],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return tmp_path


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_rejection_of_a_filed_id_is_silent(tmp_path):
    assert ARM(_round(tmp_path, "092119", ["092119-a"], ["092119-a"])) == []


def test_a_decision_without_rejections_is_silent(tmp_path):
    assert ARM(_round(tmp_path, "092119", ["092119-a"], [])) == []


def test_a_rejection_of_an_unfiled_id_is_reported(tmp_path):
    assert len(ARM(_round(tmp_path, "092119", ["092119-a"], ["092119-b"]))) == 1


def test_the_break_names_the_rejected_id(tmp_path):
    assert "'092119-b'" in ARM(_round(tmp_path, "092119", ["092119-a"], ["092119-b"]))[0]


def test_the_break_names_the_round_the_filing_sits_in(tmp_path):
    assert "123456" in ARM(_round(tmp_path, "123456", ["123456-a"], ["123456-b"]))[0]


def test_one_break_is_reported_per_unfiled_rejection(tmp_path):
    assert len(ARM(_round(tmp_path, "092119", ["092119-a"], ["092119-b", "092119-c"]))) == 2


def test_a_second_filed_id_keeps_a_rejection_silent(tmp_path):
    assert ARM(_round(tmp_path, "092119", ["092119-a", "092119-b"], ["092119-b"])) == []


def test_a_gate_directory_without_a_filing_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "092119"
    gate.mkdir(parents=True)
    (gate / "proposals_decision.json").write_text(
        json.dumps({"run_id": "092119", "rejected": [{"id": "092119-b"}]}), encoding="utf-8"
    )
    assert ARM(tmp_path) == []


def test_a_decision_without_a_rejected_list_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "092119"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text(
        json.dumps({"run_id": "092119", "proposals": [{"id": "092119-a"}]}), encoding="utf-8"
    )
    (gate / "proposals_decision.json").write_text(
        json.dumps({"run_id": "092119", "filed": ["092119-a"]}), encoding="utf-8"
    )
    assert ARM(tmp_path) == []


def test_a_filing_whose_proposals_is_not_a_list_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "092119"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text(
        json.dumps({"run_id": "092119", "proposals": {"id": "092119-a"}}), encoding="utf-8"
    )
    (gate / "proposals_decision.json").write_text(
        json.dumps({"run_id": "092119", "rejected": [{"id": "092119-b"}]}), encoding="utf-8"
    )
    assert ARM(tmp_path) == []


def test_a_rejection_without_an_id_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "092119"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text(
        json.dumps({"proposals": [{"id": "092119-a"}]}), encoding="utf-8"
    )
    (gate / "proposals_decision.json").write_text(
        json.dumps({"rejected": [{"reason": "not taken"}]}), encoding="utf-8"
    )
    assert ARM(tmp_path) == []


def test_a_blank_rejected_id_is_skipped(tmp_path):
    assert ARM(_round(tmp_path, "092119", ["092119-a"], ["   "])) == []


def test_a_rejected_id_that_is_not_text_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "092119"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text(
        json.dumps({"proposals": [{"id": "092119-a"}]}), encoding="utf-8"
    )
    (gate / "proposals_decision.json").write_text(
        json.dumps({"rejected": [{"id": 1}]}), encoding="utf-8"
    )
    assert ARM(tmp_path) == []


def test_a_rejected_entry_of_another_shape_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "092119"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text(
        json.dumps({"proposals": [{"id": "092119-a"}]}), encoding="utf-8"
    )
    (gate / "proposals_decision.json").write_text(
        json.dumps({"rejected": ["092119-b"]}), encoding="utf-8"
    )
    assert ARM(tmp_path) == []


def test_an_unreadable_decision_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "092119"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text(
        json.dumps({"proposals": [{"id": "092119-a"}]}), encoding="utf-8"
    )
    (gate / "proposals_decision.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_an_unreadable_filing_is_skipped(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "092119"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text("{not json", encoding="utf-8")
    (gate / "proposals_decision.json").write_text(
        json.dumps({"rejected": [{"id": "092119-b"}]}), encoding="utf-8"
    )
    assert ARM(tmp_path) == []


def test_a_filing_item_of_another_shape_is_not_an_id(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "092119"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text(
        json.dumps({"proposals": ["092119-a"]}), encoding="utf-8"
    )
    (gate / "proposals_decision.json").write_text(
        json.dumps({"rejected": [{"id": "092119-a"}]}), encoding="utf-8"
    )
    assert len(ARM(tmp_path)) == 1


def test_two_rounds_are_judged_apart(tmp_path):
    _round(tmp_path, "092119", ["092119-a"], [])
    _round(tmp_path, "092120", ["092120-a"], ["092119-a"])
    assert len(ARM(tmp_path)) == 1

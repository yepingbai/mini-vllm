"""A receipt names the base the decision beside it names."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_receipt_names_the_base_its_decision_names_unbound

SHA = "b727730bf51e26ab6e10aa4848b3655c697b9ff9"
OTHER = "13c211e059c54afe38a735f718badbb8d71bc7fa"


def _gate(tmp_path, run="102426"):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    return gate


def _pair(tmp_path, receipt_sha=SHA, decision_sha=SHA, run="102426"):
    gate = _gate(tmp_path, run)
    (gate / "no_gate.json").write_text(
        json.dumps({"cycle": run, "base_sha": receipt_sha}, ensure_ascii=False), encoding="utf-8"
    )
    (gate / "proposals_decision.json").write_text(
        json.dumps({"cycle": run, "base_sha": decision_sha}, ensure_ascii=False), encoding="utf-8"
    )
    return tmp_path


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_the_same_base_is_silent(tmp_path):
    assert ARM(_pair(tmp_path)) == []


def test_the_same_base_with_a_blank_pad_is_silent(tmp_path):
    assert ARM(_pair(tmp_path, receipt_sha=" " + SHA + " ")) == []


def test_two_different_bases_are_reported(tmp_path):
    assert len(ARM(_pair(tmp_path, receipt_sha=OTHER))) == 1


def test_a_decision_base_the_receipt_does_not_name_is_reported(tmp_path):
    assert len(ARM(_pair(tmp_path, decision_sha=OTHER))) == 1


def test_the_break_names_the_round(tmp_path):
    assert "123456" in ARM(_pair(tmp_path, receipt_sha=OTHER, run="123456"))[0]


def test_the_break_names_the_base_the_receipt_states(tmp_path):
    assert OTHER in ARM(_pair(tmp_path, receipt_sha=OTHER))[0]


def test_the_break_names_the_base_the_decision_states(tmp_path):
    assert SHA in ARM(_pair(tmp_path, receipt_sha=OTHER))[0]


def test_a_gate_directory_without_a_decision_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "no_gate.json").write_text(json.dumps({"base_sha": SHA}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_receipt_without_a_base_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "no_gate.json").write_text(json.dumps({"cycle": "102426"}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps({"base_sha": SHA}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_blank_receipt_base_is_skipped(tmp_path):
    assert ARM(_pair(tmp_path, receipt_sha="   ")) == []


def test_a_receipt_base_that_is_not_text_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "no_gate.json").write_text(json.dumps({"base_sha": 7}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps({"base_sha": SHA}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_decision_without_a_base_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "no_gate.json").write_text(json.dumps({"base_sha": SHA}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps({"cycle": "102426"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_blank_decision_base_is_skipped(tmp_path):
    assert ARM(_pair(tmp_path, decision_sha="  ")) == []


def test_a_decision_base_that_is_not_text_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "no_gate.json").write_text(json.dumps({"base_sha": SHA}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps({"base_sha": ["x"]}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_an_unreadable_receipt_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "no_gate.json").write_text("{not json", encoding="utf-8")
    (gate / "proposals_decision.json").write_text(json.dumps({"base_sha": SHA}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_an_unreadable_decision_is_skipped(tmp_path):
    gate = _gate(tmp_path)
    (gate / "no_gate.json").write_text(json.dumps({"base_sha": SHA}), encoding="utf-8")
    (gate / "proposals_decision.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_two_rounds_are_judged_apart(tmp_path):
    _pair(tmp_path, run="102426")
    _pair(tmp_path, receipt_sha=OTHER, run="102427")
    assert len(ARM(tmp_path)) == 1


def test_the_break_is_one_line_per_round(tmp_path):
    assert "\n" not in ARM(_pair(tmp_path, receipt_sha=OTHER))[0]

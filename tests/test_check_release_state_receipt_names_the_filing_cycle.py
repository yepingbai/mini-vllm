"""A receipt names the cycle the proposals file beside it names."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_receipt_names_the_cycle_its_filing_names_unbound


def _gate(tmp_path, run):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    return gate


def _pair(tmp_path, receipt="114053", filed="114053", run="114053"):
    gate = _gate(tmp_path, run)
    (gate / "no_gate.json").write_text(json.dumps({"cycle": receipt}), encoding="utf-8")
    (gate / "proposals.json").write_text(json.dumps({"cycle": filed, "proposals": []}), encoding="utf-8")
    return tmp_path


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_the_same_cycle_is_silent(tmp_path):
    assert ARM(_pair(tmp_path)) == []


def test_the_same_cycle_with_blank_pads_is_silent(tmp_path):
    assert ARM(_pair(tmp_path, receipt=" 114053 ", filed=" 114053")) == []


def test_another_cycle_is_reported(tmp_path):
    assert len(ARM(_pair(tmp_path, filed="114054"))) == 1


def test_the_break_names_the_round(tmp_path):
    assert "123456" in ARM(_pair(tmp_path, filed="114054", run="123456"))[0]


def test_the_break_names_the_receipt_cycle(tmp_path):
    assert "'114053'" in ARM(_pair(tmp_path, filed="114054"))[0]


def test_the_break_names_the_filing_cycle(tmp_path):
    assert "'114054'" in ARM(_pair(tmp_path, filed="114054"))[0]


def test_a_gate_directory_without_a_filing_is_skipped(tmp_path):
    gate = _gate(tmp_path, "114053")
    (gate / "no_gate.json").write_text(json.dumps({"cycle": "114053"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_receipt_without_a_cycle_is_skipped(tmp_path):
    gate = _gate(tmp_path, "114053")
    (gate / "no_gate.json").write_text(json.dumps({"kind": "no_gate"}), encoding="utf-8")
    (gate / "proposals.json").write_text(json.dumps({"cycle": "114054"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_blank_receipt_cycle_is_skipped(tmp_path):
    assert ARM(_pair(tmp_path, receipt="   ")) == []


def test_a_receipt_cycle_that_is_not_text_is_skipped(tmp_path):
    gate = _gate(tmp_path, "114053")
    (gate / "no_gate.json").write_text(json.dumps({"cycle": 114053}), encoding="utf-8")
    (gate / "proposals.json").write_text(json.dumps({"cycle": "114054"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_filing_without_a_cycle_is_skipped(tmp_path):
    gate = _gate(tmp_path, "114053")
    (gate / "no_gate.json").write_text(json.dumps({"cycle": "114053"}), encoding="utf-8")
    (gate / "proposals.json").write_text(json.dumps({"proposals": []}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_blank_filing_cycle_is_skipped(tmp_path):
    assert ARM(_pair(tmp_path, filed="  ")) == []


def test_a_filing_cycle_that_is_not_text_is_skipped(tmp_path):
    gate = _gate(tmp_path, "114053")
    (gate / "no_gate.json").write_text(json.dumps({"cycle": "114053"}), encoding="utf-8")
    (gate / "proposals.json").write_text(json.dumps({"cycle": ["114053"]}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_an_unreadable_receipt_is_skipped(tmp_path):
    gate = _gate(tmp_path, "114053")
    (gate / "no_gate.json").write_text("{not json", encoding="utf-8")
    (gate / "proposals.json").write_text(json.dumps({"cycle": "114053"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_an_unreadable_filing_is_skipped(tmp_path):
    gate = _gate(tmp_path, "114053")
    (gate / "no_gate.json").write_text(json.dumps({"cycle": "114053"}), encoding="utf-8")
    (gate / "proposals.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_filing_that_is_not_an_object_is_skipped(tmp_path):
    gate = _gate(tmp_path, "114053")
    (gate / "no_gate.json").write_text(json.dumps({"cycle": "114053"}), encoding="utf-8")
    (gate / "proposals.json").write_text(json.dumps(["114054"]), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_receipt_that_is_not_an_object_is_skipped(tmp_path):
    gate = _gate(tmp_path, "114053")
    (gate / "no_gate.json").write_text(json.dumps(["114054"]), encoding="utf-8")
    (gate / "proposals.json").write_text(json.dumps({"cycle": "114053"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_two_rounds_are_judged_apart(tmp_path):
    _pair(tmp_path, run="114053")
    _pair(tmp_path, filed="114099", run="114054")
    assert len(ARM(tmp_path)) == 1

"""A filing's ``cycle`` must be the cycle its suite record names."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_filing_names_the_cycle_its_suite_record_names_unbound


def _gate(tmp_path, run="175055"):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    return gate


def _filing(gate, cycle):
    (gate / "proposals.json").write_text(json.dumps({"cycle": cycle}), encoding="utf-8")


def _suite(gate, cycle):
    (gate / "pytest.json").write_text(json.dumps({"cycle": cycle}), encoding="utf-8")


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_filing_with_no_suite_record_is_not_judged(tmp_path):
    _filing(_gate(tmp_path), "175055")
    assert ARM(tmp_path) == []


def test_one_cycle_on_both_sides_is_silent(tmp_path):
    gate = _gate(tmp_path)
    _filing(gate, "175055")
    _suite(gate, "175055")
    assert ARM(tmp_path) == []


def test_two_different_cycles_are_reported(tmp_path):
    gate = _gate(tmp_path)
    _filing(gate, "175055")
    _suite(gate, "171700-r2")
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "175055" in bad[0] and "171700-r2" in bad[0]


def test_the_finding_names_the_filing_it_read(tmp_path):
    gate = _gate(tmp_path)
    _filing(gate, "175055")
    _suite(gate, "171700-r2")
    assert "gates/175055/proposals.json" in ARM(tmp_path)[0]


def test_the_finding_says_which_record_disagrees(tmp_path):
    gate = _gate(tmp_path)
    _filing(gate, "175055")
    _suite(gate, "171700-r2")
    assert "pytest.json" in ARM(tmp_path)[0]


def test_a_filing_with_no_cycle_is_not_judged(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals.json").write_text(json.dumps({}), encoding="utf-8")
    _suite(gate, "171700-r2")
    assert ARM(tmp_path) == []


def test_a_suite_record_with_no_cycle_is_not_judged(tmp_path):
    gate = _gate(tmp_path)
    _filing(gate, "175055")
    (gate / "pytest.json").write_text(json.dumps({"files": 774}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_blank_filing_cycle_is_not_judged(tmp_path):
    gate = _gate(tmp_path)
    _filing(gate, "  ")
    _suite(gate, "171700-r2")
    assert ARM(tmp_path) == []


def test_a_blank_suite_cycle_is_not_judged(tmp_path):
    gate = _gate(tmp_path)
    _filing(gate, "175055")
    _suite(gate, "")
    assert ARM(tmp_path) == []


def test_a_filing_cycle_that_is_not_text_is_not_judged(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals.json").write_text(json.dumps({"cycle": 175055}), encoding="utf-8")
    _suite(gate, "171700-r2")
    assert ARM(tmp_path) == []


def test_a_suite_cycle_that_is_not_text_is_not_judged(tmp_path):
    gate = _gate(tmp_path)
    _filing(gate, "175055")
    (gate / "pytest.json").write_text(json.dumps({"cycle": None}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_surrounding_whitespace_is_not_a_difference(tmp_path):
    gate = _gate(tmp_path)
    _filing(gate, " 175055 ")
    _suite(gate, "175055")
    assert ARM(tmp_path) == []


def test_a_proposals_file_kept_as_prose_is_not_judged(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals.json").write_text(json.dumps([{"cycle": "175055"}]), encoding="utf-8")
    _suite(gate, "171700-r2")
    assert ARM(tmp_path) == []


def test_a_suite_record_that_is_not_an_object_is_not_judged(tmp_path):
    gate = _gate(tmp_path)
    _filing(gate, "175055")
    (gate / "pytest.json").write_text(json.dumps(["175055"]), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_two_rounds_are_judged_apart(tmp_path):
    gate = _gate(tmp_path)
    _filing(gate, "175055")
    _suite(gate, "175055")
    other = tmp_path / "benchmarks" / "results" / "gates" / "180001"
    other.mkdir(parents=True, exist_ok=True)
    (other / "proposals.json").write_text(json.dumps({"cycle": "180001"}), encoding="utf-8")
    (other / "pytest.json").write_text(json.dumps({"cycle": "180002"}), encoding="utf-8")
    bad = ARM(tmp_path)
    assert len(bad) == 1
    assert "180001" in bad[0]


def test_a_broken_json_file_is_not_judged(tmp_path):
    gate = _gate(tmp_path)
    (gate / "proposals.json").write_text("{not json", encoding="utf-8")
    _suite(gate, "171700-r2")
    assert ARM(tmp_path) == []


def test_a_broken_suite_record_is_not_judged(tmp_path):
    gate = _gate(tmp_path)
    _filing(gate, "175055")
    (gate / "pytest.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_the_real_archive_is_green(tmp_path):
    assert ARM(ROOT) == []

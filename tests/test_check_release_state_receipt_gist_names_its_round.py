"""A receipt's gist ends by naming the round the receipt describes."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_receipt_s_gist_ends_with_the_round_it_describes_unbound


def _write(tmp_path, run, doc, name="no_gate.json"):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    body = doc if isinstance(doc, str) else json.dumps(doc, ensure_ascii=False)
    (gate / name).write_text(body, encoding="utf-8")
    return tmp_path


def _repo(tmp_path, pairs=(("033233", {"gist": "一条只读臂（只读，033233）"}),)):
    for run, doc in pairs:
        _write(tmp_path, run, doc)
    return tmp_path


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_receipt_in_place_is_silent(tmp_path):
    assert ARM(_repo(tmp_path)) == []


def test_two_receipts_in_place_are_silent(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("033233", {"gist": "甲（只读，033233）"}),
                                      ("030509", {"gist": "乙（只读，030509）"})))) == []


def test_a_gist_citing_another_round_is_one_break(tmp_path):
    findings = ARM(_repo(tmp_path, pairs=(("033233", {"gist": "甲（只读，030509）"}),)))
    assert len(findings) == 1


def test_the_break_names_the_directory(tmp_path):
    findings = ARM(_repo(tmp_path, pairs=(("033233", {"gist": "甲（只读，030509）"}),)))
    assert "033233" in findings[0]


def test_the_break_names_the_round_the_gist_cites(tmp_path):
    findings = ARM(_repo(tmp_path, pairs=(("033233", {"gist": "甲（只读，030509）"}),)))
    assert "030509" in findings[0]


def test_the_break_names_the_file(tmp_path):
    findings = ARM(_repo(tmp_path, pairs=(("033233", {"gist": "甲（只读，030509）"}),)))
    assert "no_gate.json" in findings[0]


def test_a_gist_without_a_parenthetical_is_not_judged(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("033233", {"gist": "一条只读臂，没有括号"}),))) == []


def test_a_parenthetical_without_a_run_id_is_not_judged(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("033233", {"gist": "一条只读臂（只读）"}),))) == []


def test_a_receipt_without_a_gist_is_not_judged(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("033233", {"cycle": "033233"}),))) == []


def test_a_gist_that_is_not_a_string_is_not_judged(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("033233", {"gist": 1}),))) == []


def test_a_receipt_that_does_not_parse_is_not_judged(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("033233", "{not json"),))) == []


def test_a_collision_suffix_is_named_by_the_id_it_collided_with(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("042002-r2", {"gist": "一条只读臂（只读，042002）"}),))) == []


def test_a_collision_suffix_record_citing_a_third_round_is_one_break(tmp_path):
    findings = ARM(_repo(tmp_path, pairs=(("042002-r2", {"gist": "一条只读臂（只读，030509）"}),)))
    assert len(findings) == 1


def test_ascii_parentheses_are_read_the_same_way(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("033233", {"gist": "一条只读臂 (只读, 033233)"}),))) == []


def test_trailing_space_after_the_parenthetical_is_no_difference(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("033233", {"gist": "一条只读臂（只读，033233）  "}),))) == []


def test_two_ids_in_the_parenthetical_with_its_own_one_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("033233", {"gist": "甲（对比 030509，033233）"}),))) == []


def test_a_seven_digit_number_is_not_an_id(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("033233", {"gist": "甲（只读，1033233）"}),))) == []


def test_a_gate_receipt_gist_is_not_read_here(tmp_path):
    _write(tmp_path, "033233", {"gist": "甲（只读，030509）"}, name="gate.json")
    assert ARM(tmp_path) == []

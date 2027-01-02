"""A record's cycle is the gate directory the record sits in."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._every_gate_record_names_the_directory_that_holds_it_unbound


def _write(tmp_path, run, name, doc):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    body = doc if isinstance(doc, str) else json.dumps(doc)
    (gate / name).write_text(body, encoding="utf-8")
    return tmp_path


def _repo(tmp_path, entries=(("030509", "no_gate.json", {"cycle": "030509"}),)):
    for run, name, doc in entries:
        _write(tmp_path, run, name, doc)
    return tmp_path


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_gates_tree_without_records_is_silent(tmp_path):
    (tmp_path / "benchmarks" / "results" / "gates").mkdir(parents=True)
    assert ARM(tmp_path) == []


def test_one_record_in_place_is_silent(tmp_path):
    assert ARM(_repo(tmp_path)) == []


def test_two_names_in_place_are_silent(tmp_path):
    assert ARM(_repo(tmp_path, entries=(("030509", "no_gate.json", {"cycle": "030509"}),
                                       ("030509", "pytest.json", {"cycle": "030509"})))) == []


def test_two_rounds_in_place_are_silent(tmp_path):
    assert ARM(_repo(tmp_path, entries=(("030509", "no_gate.json", {"cycle": "030509"}),
                                       ("020623", "lane_p1.json", {"cycle": "020623"})))) == []


def test_a_record_naming_another_round_is_one_break(tmp_path):
    findings = ARM(_repo(tmp_path, entries=(("030509", "comparison.json", {"cycle": "020623"}),)))
    assert len(findings) == 1


def test_the_break_names_the_directory(tmp_path):
    findings = ARM(_repo(tmp_path, entries=(("030509", "comparison.json", {"cycle": "020623"}),)))
    assert "030509" in findings[0]


def test_the_break_names_the_cycle_it_states(tmp_path):
    findings = ARM(_repo(tmp_path, entries=(("030509", "comparison.json", {"cycle": "020623"}),)))
    assert "020623" in findings[0]


def test_the_break_names_the_file(tmp_path):
    findings = ARM(_repo(tmp_path, entries=(("030509", "comparison.json", {"cycle": "020623"}),)))
    assert "comparison.json" in findings[0]


def test_a_lane_receipt_is_read_like_any_other(tmp_path):
    findings = ARM(_repo(tmp_path, entries=(("030509", "lane_a7packet.json", {"cycle": "000001"}),)))
    assert len(findings) == 1


def test_a_timed_path_proof_is_read_like_any_other(tmp_path):
    findings = ARM(_repo(tmp_path, entries=(("030509", "timed_path_proof.json", {"cycle": "000001"}),)))
    assert len(findings) == 1


def test_one_record_off_among_three_is_one_break(tmp_path):
    findings = ARM(_repo(tmp_path, entries=(("000001", "no_gate.json", {"cycle": "000001"}),
                                            ("000002", "pytest.json", {"cycle": "000009"}),
                                            ("000003", "gate.json", {"cycle": "000003"}))))
    assert len(findings) == 1


def test_two_records_swapped_are_two_breaks(tmp_path):
    findings = ARM(_repo(tmp_path, entries=(("000001", "no_gate.json", {"cycle": "000002"}),
                                            ("000002", "no_gate.json", {"cycle": "000001"}))))
    assert len(findings) == 2


def test_a_cycle_written_as_a_number_is_not_judged(tmp_path):
    assert ARM(_repo(tmp_path, entries=(("030509", "no_gate.json", {"cycle": 30509}),))) == []


def test_a_record_without_a_cycle_is_not_judged(tmp_path):
    assert ARM(_repo(tmp_path, entries=(("030509", "no_gate.json", {"run_id": "030509"}),))) == []


def test_a_record_that_is_a_list_is_not_judged(tmp_path):
    assert ARM(_repo(tmp_path, entries=(("030509", "no_gate.json", "[]"),))) == []


def test_a_record_that_does_not_parse_is_not_judged(tmp_path):
    assert ARM(_repo(tmp_path, entries=(("030509", "no_gate.json", "{not json"),))) == []


def test_a_trailing_space_in_the_cycle_is_a_break(tmp_path):
    findings = ARM(_repo(tmp_path, entries=(("030509", "no_gate.json", {"cycle": "030509 "}),)))
    assert len(findings) == 1


def test_a_file_below_the_run_directory_is_not_read(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "030509" / "nested"
    gate.mkdir(parents=True)
    (gate / "no_gate.json").write_text(json.dumps({"cycle": "020623"}), encoding="utf-8")
    assert ARM(tmp_path) == []

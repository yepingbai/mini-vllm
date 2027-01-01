"""A proposals record names the round whose gate directory holds it."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._the_proposal_record_names_the_round_it_was_filed_in_unbound


def _record(tmp_path, run, doc):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "proposals.json").write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def _repo(tmp_path, pairs=(("023429", {"cycle": "023429"}),)):
    for run, doc in pairs:
        _record(tmp_path, run, doc)
    return tmp_path


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_gates_tree_without_records_is_silent(tmp_path):
    (tmp_path / "benchmarks" / "results" / "gates").mkdir(parents=True)
    assert ARM(tmp_path) == []


def test_one_record_in_place_is_silent(tmp_path):
    assert ARM(_repo(tmp_path)) == []


def test_two_records_in_place_are_silent(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("023429", {"cycle": "023429"}),
                                      ("020623", {"cycle": "020623"})))) == []


def test_a_record_naming_another_round_is_one_break(tmp_path):
    findings = ARM(_repo(tmp_path, pairs=(("023429", {"cycle": "020623"}),)))
    assert len(findings) == 1


def test_the_break_names_the_directory_it_sits_in(tmp_path):
    findings = ARM(_repo(tmp_path, pairs=(("023429", {"cycle": "020623"}),)))
    assert "023429" in findings[0]


def test_the_break_names_the_round_the_record_states(tmp_path):
    findings = ARM(_repo(tmp_path, pairs=(("023429", {"cycle": "020623"}),)))
    assert "020623" in findings[0]


def test_the_break_names_the_file_it_read(tmp_path):
    findings = ARM(_repo(tmp_path, pairs=(("023429", {"cycle": "020623"}),)))
    assert "proposals.json" in findings[0]


def test_one_record_off_among_three_is_one_break(tmp_path):
    findings = ARM(_repo(tmp_path, pairs=(("000001", {"cycle": "000001"}),
                                          ("000002", {"cycle": "000009"}),
                                          ("000003", {"cycle": "000003"}))))
    assert len(findings) == 1


def test_two_records_off_among_three_are_two_breaks(tmp_path):
    findings = ARM(_repo(tmp_path, pairs=(("000001", {"cycle": "000002"}),
                                          ("000002", {"cycle": "000001"}),
                                          ("000003", {"cycle": "000003"}))))
    assert len(findings) == 2


def test_a_cycle_written_as_a_number_is_not_judged(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("023429", {"cycle": 23429}),))) == []


def test_a_record_without_a_cycle_is_not_judged(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("023429", {"run_id": "023429"}),))) == []


def test_a_record_that_is_a_list_is_not_judged(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "023429"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text("[]", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_record_that_does_not_parse_is_not_judged(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "023429"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text("{not json", encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_trailing_space_in_the_cycle_is_a_break(tmp_path):
    findings = ARM(_repo(tmp_path, pairs=(("023429", {"cycle": "023429 "}),)))
    assert len(findings) == 1


def test_a_cycle_naming_a_longer_id_is_a_break(tmp_path):
    findings = ARM(_repo(tmp_path, pairs=(("023429", {"cycle": "0234290"}),)))
    assert len(findings) == 1


def test_a_record_below_the_run_directory_is_not_read(tmp_path):
    gate = tmp_path / "benchmarks" / "results" / "gates" / "023429" / "nested"
    gate.mkdir(parents=True)
    (gate / "proposals.json").write_text(json.dumps({"cycle": "020623"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_a_record_at_the_gates_root_is_not_read(tmp_path):
    gates = tmp_path / "benchmarks" / "results" / "gates"
    gates.mkdir(parents=True)
    (gates / "proposals.json").write_text(json.dumps({"cycle": "020623"}), encoding="utf-8")
    assert ARM(tmp_path) == []


def test_extra_keys_beside_a_matching_cycle_are_not_judged(tmp_path):
    doc = {"cycle": "023429", "run_id": "020623", "branch": "bench-dev-improved-020623-agent1"}
    assert ARM(_repo(tmp_path, pairs=(("023429", doc),))) == []

"""A no-gate receipt names its outcome the same way in both of its fields."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_release_state  # noqa: E402

ARM = check_release_state._a_no_gate_artifact_names_one_outcome_twice_unbound


def _write(tmp_path, run, doc, name="no_gate.json"):
    gate = tmp_path / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    body = doc if isinstance(doc, str) else json.dumps(doc, ensure_ascii=False)
    (gate / name).write_text(body, encoding="utf-8")
    return tmp_path


def _repo(tmp_path, pairs=(("043108", {"decision": "rejected", "verdict": "rejected"}),)):
    for run, doc in pairs:
        _write(tmp_path, run, doc)
    return tmp_path


def test_a_tree_without_gates_is_silent(tmp_path):
    assert ARM(tmp_path) == []


def test_a_receipt_that_agrees_is_silent(tmp_path):
    assert ARM(_repo(tmp_path)) == []


def test_two_receipts_that_agree_are_silent(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("043108", {"decision": "rejected", "verdict": "rejected"}),
                                      ("040912", {"decision": "rejected", "verdict": "rejected"})))) == []


def test_an_accepted_pair_that_agrees_is_silent(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("043108", {"decision": "accepted", "verdict": "accepted"}),))) == []


def test_a_receipt_that_disagrees_is_reported(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("043108", {"decision": "rejected", "verdict": "accepted"}),))) != []


def test_the_break_names_the_two_words_it_read(tmp_path):
    found = ARM(_repo(tmp_path, pairs=(("043108", {"decision": "rejected", "verdict": "accepted"}),)))
    assert len(found) == 1
    assert "'rejected'" in found[0] and "'accepted'" in found[0]


def test_the_break_names_the_directory_that_holds_the_receipt(tmp_path):
    found = ARM(_repo(tmp_path, pairs=(("043108", {"decision": "rejected", "verdict": "accepted"}),)))
    assert "gates/043108/no_gate.json" in found[0]


def test_a_receipt_missing_its_decision_is_skipped(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("043108", {"verdict": "accepted"}),))) == []


def test_a_receipt_missing_its_verdict_is_skipped(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("043108", {"decision": "rejected"}),))) == []


def test_a_receipt_with_no_outcome_fields_is_skipped(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("043108", {"gist": "一条只读臂"}),))) == []


def test_a_non_string_decision_is_skipped(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("043108", {"decision": True, "verdict": "rejected"}),))) == []


def test_a_non_string_verdict_is_skipped(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("043108", {"decision": "rejected", "verdict": None}),))) == []


def test_a_receipt_that_does_not_parse_is_skipped(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("043108", "{not json"),))) == []


def test_a_receipt_that_is_not_an_object_is_skipped(tmp_path):
    assert ARM(_repo(tmp_path, pairs=(("043108", "[1, 2, 3]"),))) == []


def test_only_the_disagreeing_receipt_is_reported(tmp_path):
    found = ARM(_repo(tmp_path, pairs=(("043108", {"decision": "rejected", "verdict": "rejected"}),
                                       ("040912", {"decision": "rejected", "verdict": "accepted"}))))
    assert len(found) == 1 and "040912" in found[0]


def test_both_disagreeing_receipts_are_reported(tmp_path):
    found = ARM(_repo(tmp_path, pairs=(("043108", {"decision": "rejected", "verdict": "accepted"}),
                                       ("040912", {"decision": "accepted", "verdict": "rejected"}))))
    assert len(found) == 2


def test_many_agreeing_receipts_are_all_silent(tmp_path):
    pairs = tuple((f"04{n:04d}", {"decision": "rejected", "verdict": "rejected"}) for n in range(30))
    assert ARM(_repo(tmp_path, pairs=pairs)) == []


def test_the_arm_reads_no_gate_receipts_rather_than_gate_artifacts(tmp_path):
    _write(tmp_path, "043108", {"decision": "rejected", "verdict": "accepted"}, name="gate.json")
    assert ARM(tmp_path) == []


def test_the_break_says_one_round_was_given_two_outcomes(tmp_path):
    found = ARM(_repo(tmp_path, pairs=(("043108", {"decision": "accepted", "verdict": "rejected"}),)))
    assert "two outcomes for one round" in found[0]

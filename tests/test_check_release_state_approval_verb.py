"""``tl_approved`` is the boolean half of the receipt beside it, and unread.

428 artifacts say ``tl_approved: true`` beside an ``APPROVED:<id>`` receipt; one
says ``false`` (130438) beside nothing; seven spell absence as null; 92 carry a
receipt and no boolean at all.  Every reader in the module reads the receipt and
none reads the boolean, so the two halves were never compared.  These pins hold
the agreement rule, and the null-is-absence decision that the ledger's ``kind``
needed too.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _artifact(root, run, body):
    gate = Path(root) / "benchmarks" / "results" / "gates" / run
    gate.mkdir(parents=True, exist_ok=True)
    (gate / "no_gate.json").write_text(json.dumps(body))


def test_true_beside_an_approval_receipt_is_green(tmp_path):
    _artifact(tmp_path, "120000", {"tl_approved": True,
                                   "tl_approval": "APPROVED:proposal-a"})
    assert crs._artifact_approval_verb_unbound(tmp_path) == []


def test_false_beside_no_receipt_is_green(tmp_path):
    _artifact(tmp_path, "120001", {"tl_approved": False})
    assert crs._artifact_approval_verb_unbound(tmp_path) == []


def test_true_beside_no_receipt_is_red(tmp_path):
    _artifact(tmp_path, "120002", {"tl_approved": True})
    problems = crs._artifact_approval_verb_unbound(tmp_path)
    assert len(problems) == 1 and "not an APPROVED" in problems[0]


def test_true_beside_a_bare_verdict_is_red(tmp_path):
    _artifact(tmp_path, "120003", {"tl_approved": True, "tl_approval": "APPROVED"})
    problems = crs._artifact_approval_verb_unbound(tmp_path)
    assert len(problems) == 1 and "not an APPROVED" in problems[0]


def test_false_beside_an_approval_receipt_is_red(tmp_path):
    _artifact(tmp_path, "120004", {"tl_approved": False,
                                   "tl_approval": "APPROVED:proposal-a"})
    problems = crs._artifact_approval_verb_unbound(tmp_path)
    assert len(problems) == 1 and "names 'proposal-a'" in problems[0]


def test_a_non_boolean_is_red(tmp_path):
    _artifact(tmp_path, "120005", {"tl_approved": "true"})
    problems = crs._artifact_approval_verb_unbound(tmp_path)
    assert len(problems) == 1 and "not a boolean" in problems[0]


def test_a_null_boolean_is_absence_not_a_defect(tmp_path):
    _artifact(tmp_path, "120006", {"tl_approved": None})
    assert crs._artifact_approval_verb_unbound(tmp_path) == []


def test_an_artifact_without_the_field_is_not_judged(tmp_path):
    _artifact(tmp_path, "120007", {"tl_approval": "SIGNED:memory-capacity-120007"})
    assert crs._artifact_approval_verb_unbound(tmp_path) == []


def test_a_gate_json_is_read_as_well_as_a_no_gate_json(tmp_path):
    gate = Path(tmp_path) / "benchmarks" / "results" / "gates" / "120008"
    gate.mkdir(parents=True)
    (gate / "gate.json").write_text(json.dumps({"tl_approved": True}))
    problems = crs._artifact_approval_verb_unbound(tmp_path)
    assert len(problems) == 1 and "120008" in problems[0]


def test_the_real_archive_agrees():
    assert crs._artifact_approval_verb_unbound(ROOT) == []


def test_the_reader_actually_saw_both_halves():
    """A reader that never entered the loop would pass the test above."""
    gates = ROOT / "benchmarks" / "results" / "gates"
    seen = {"true": 0, "false": 0, "null": 0}
    for path in sorted(list(gates.glob("*/no_gate.json")) + list(gates.glob("*/gate.json"))):
        record = json.loads(path.read_text())
        if "tl_approved" not in record:
            continue
        value = record["tl_approved"]
        seen["null" if value is None else ("true" if value else "false")] += 1
    assert seen["true"] > 400
    assert seen["false"] == 1
    assert seen["null"] == 7

"""A verdict and the decision it executes must record the same approval.

``no_gate.json``/``gate.json`` and ``proposals_decision.json`` sit in one
directory and both stamp ``tl_approval``.  The decision records what the TL
approved; the verdict repeats it as the authority it ran under.  A verdict naming
a different approval than its own decision ran under an authorization the decision
never gave, and each file reads fine alone.

Measured: 63 directories state the field on both sides and every pair agrees.
454 artifacts name no approval at all and are left unjudged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _dir(root, run, verdict=None, decision=None, name="no_gate.json"):
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    if verdict is not None:
        (folder / name).write_text(json.dumps(verdict))
    if decision is not None:
        (folder / "proposals_decision.json").write_text(json.dumps(decision))
    return folder


def test_the_same_approval_is_green(tmp_path):
    _dir(tmp_path, "140000", {"tl_approval": "APPROVED:row-suite-artifact"},
         {"tl_approval": "APPROVED:row-suite-artifact"})
    assert crs._approval_agreement_unbound(tmp_path) == []


def test_a_gate_verdict_is_judged_too(tmp_path):
    _dir(tmp_path, "140001", {"tl_approval": "APPROVED:a"}, {"tl_approval": "APPROVED:a"},
         name="gate.json")
    assert crs._approval_agreement_unbound(tmp_path) == []


def test_a_different_proposal_is_red(tmp_path):
    _dir(tmp_path, "140002", {"tl_approval": "APPROVED:perf-lever"},
         {"tl_approval": "APPROVED:row-suite-artifact"})
    bad = crs._approval_agreement_unbound(tmp_path)
    assert len(bad) == 1 and bad[0].startswith("140002:")


def test_the_text_names_the_verdict_and_both_approvals(tmp_path):
    _dir(tmp_path, "140003", {"tl_approval": "APPROVED:x"}, {"tl_approval": "APPROVED:y"})
    text = crs._approval_agreement_unbound(tmp_path)[0]
    assert "no_gate.json" in text and "'APPROVED:x'" in text and "'APPROVED:y'" in text


def test_a_gate_verdict_with_a_different_approval_is_red(tmp_path):
    _dir(tmp_path, "140004", {"tl_approval": "APPROVED:g"}, {"tl_approval": "APPROVED:d"},
         name="gate.json")
    bad = crs._approval_agreement_unbound(tmp_path)
    assert len(bad) == 1 and "gate.json" in bad[0]


def test_an_artifact_naming_no_approval_is_not_judged(tmp_path):
    _dir(tmp_path, "140005", {"passed": False}, {"tl_approval": "APPROVED:a"})
    assert crs._approval_agreement_unbound(tmp_path) == []


def test_a_decision_naming_no_approval_is_not_judged(tmp_path):
    _dir(tmp_path, "140006", {"tl_approval": "APPROVED:a"}, {"cycle": "140006"})
    assert crs._approval_agreement_unbound(tmp_path) == []


def test_an_empty_string_is_not_judged(tmp_path):
    _dir(tmp_path, "140007", {"tl_approval": ""}, {"tl_approval": "APPROVED:a"})
    assert crs._approval_agreement_unbound(tmp_path) == []


def test_a_non_string_approval_is_not_judged(tmp_path):
    _dir(tmp_path, "140008", {"tl_approval": ["APPROVED:a"]}, {"tl_approval": "APPROVED:a"})
    assert crs._approval_agreement_unbound(tmp_path) == []


def test_surrounding_space_is_not_a_disagreement(tmp_path):
    _dir(tmp_path, "140009", {"tl_approval": " APPROVED:a "}, {"tl_approval": "APPROVED:a"})
    assert crs._approval_agreement_unbound(tmp_path) == []


def test_case_still_matters(tmp_path):
    _dir(tmp_path, "140010", {"tl_approval": "approved:a"}, {"tl_approval": "APPROVED:a"})
    assert len(crs._approval_agreement_unbound(tmp_path)) == 1


def test_a_verdict_without_a_decision_is_not_judged(tmp_path):
    _dir(tmp_path, "140011", {"tl_approval": "APPROVED:a"})
    assert crs._approval_agreement_unbound(tmp_path) == []


def test_a_decision_without_a_verdict_is_not_judged(tmp_path):
    _dir(tmp_path, "140012", None, {"tl_approval": "APPROVED:a"})
    assert crs._approval_agreement_unbound(tmp_path) == []


def test_a_file_that_does_not_parse_is_not_judged(tmp_path):
    folder = _dir(tmp_path, "140013", {"tl_approval": "APPROVED:a"}, None)
    (folder / "proposals_decision.json").write_text("{oops")
    assert crs._approval_agreement_unbound(tmp_path) == []


def test_an_empty_tree_is_green(tmp_path):
    assert crs._approval_agreement_unbound(tmp_path) == []

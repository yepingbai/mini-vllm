"""The suite quote in a decision must be the counts its own citation holds.

``_artifact_suite_counts_unbound`` binds that quote inside the two gate artifacts
and only there.  The decision repeats the suite result as the evidence it decided
on, and nothing read the numbers on the decision side.

Measured: 350 quotes of ``failed``/``errors``/``skipped`` sit in decision
documents beside a countable citation, and every one equals the cited record.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402


def _suite(root, run, counts):
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pytest.json").write_text(json.dumps(counts))
    return f"benchmarks/results/gates/{run}/pytest.json"


def _doc(root, run, quoted, cited, name="proposals_decision.json"):
    folder = Path(root) / "benchmarks" / "results" / "gates" / run
    folder.mkdir(parents=True, exist_ok=True)
    block = dict(quoted)
    block["artifact"] = cited
    (folder / name).write_text(json.dumps({"test_suite": block}))


def test_a_quote_matching_the_cited_record_is_green(tmp_path):
    cited = _suite(tmp_path, "200000", {"passed": 12, "failed": 0, "errors": 0, "skipped": 0})
    _doc(tmp_path, "200000", {"failed": 0}, cited)
    assert crs._suite_quote_agreement_unbound(tmp_path) == []


def test_a_failure_count_the_cited_record_does_not_report_is_red(tmp_path):
    cited = _suite(tmp_path, "200001", {"passed": 12, "failed": 0})
    _doc(tmp_path, "200001", {"failed": 1}, cited)
    bad = crs._suite_quote_agreement_unbound(tmp_path)
    assert len(bad) == 1 and "failed=1" in bad[0] and "reports 0" in bad[0]


def test_an_error_count_mismatch_is_red(tmp_path):
    cited = _suite(tmp_path, "200002", {"passed": 12, "errors": 3})
    _doc(tmp_path, "200002", {"errors": 0}, cited)
    assert len(crs._suite_quote_agreement_unbound(tmp_path)) == 1


def test_a_skipped_count_mismatch_is_red(tmp_path):
    cited = _suite(tmp_path, "200003", {"passed": 12, "skipped": 2})
    _doc(tmp_path, "200003", {"skipped": 0}, cited)
    assert len(crs._suite_quote_agreement_unbound(tmp_path)) == 1


def test_the_text_names_the_document_and_the_citation(tmp_path):
    cited = _suite(tmp_path, "200004", {"failed": 0})
    _doc(tmp_path, "200004", {"failed": 2}, cited)
    text = crs._suite_quote_agreement_unbound(tmp_path)[0]
    assert "200004/proposals_decision.json" in text and "pytest.json" in text


def test_the_gate_artifacts_are_left_to_the_older_arm(tmp_path):
    """That arm owns them, grandfathers included; this one must not double-read."""
    cited = _suite(tmp_path, "200005", {"failed": 0})
    _doc(tmp_path, "200005", {"failed": 3}, cited, name="no_gate.json")
    assert crs._suite_quote_agreement_unbound(tmp_path) == []
    assert len(crs._artifact_suite_counts_unbound(tmp_path)) == 1


def test_the_pass_count_is_not_judged(tmp_path):
    """Seven decisions keep 0 there while citing hundreds of passing tests."""
    cited = _suite(tmp_path, "200006", {"passed": 992, "failed": 0})
    _doc(tmp_path, "200006", {"passed": 0, "failed": 0}, cited)
    assert crs._suite_quote_agreement_unbound(tmp_path) == []


def test_an_empty_citation_is_not_judged(tmp_path):
    _doc(tmp_path, "200007", {"failed": 1}, "")
    assert crs._suite_quote_agreement_unbound(tmp_path) == []


def test_a_citation_that_names_no_file_is_not_judged(tmp_path):
    _doc(tmp_path, "200008", {"failed": 1}, "benchmarks/results/gates/200008/absent.json")
    assert crs._suite_quote_agreement_unbound(tmp_path) == []


def test_a_count_without_a_quoted_side_is_not_judged(tmp_path):
    cited = _suite(tmp_path, "200009", {"failed": 0})
    _doc(tmp_path, "200009", {"passed": 5}, cited)
    assert crs._suite_quote_agreement_unbound(tmp_path) == []


def test_a_count_without_a_recorded_side_is_not_judged(tmp_path):
    cited = _suite(tmp_path, "200010", {"passed": 5})
    _doc(tmp_path, "200010", {"failed": 1}, cited)
    assert crs._suite_quote_agreement_unbound(tmp_path) == []


def test_a_spelled_count_is_not_a_count(tmp_path):
    cited = _suite(tmp_path, "200011", {"failed": 0})
    _doc(tmp_path, "200011", {"failed": "1"}, cited)
    assert crs._suite_quote_agreement_unbound(tmp_path) == []


def test_a_boolean_count_is_not_a_count(tmp_path):
    cited = _suite(tmp_path, "200012", {"failed": 0})
    _doc(tmp_path, "200012", {"failed": True}, cited)
    assert crs._suite_quote_agreement_unbound(tmp_path) == []


def test_a_document_without_a_citation_block_is_not_judged(tmp_path):
    folder = Path(tmp_path) / "benchmarks" / "results" / "gates" / "200013"
    folder.mkdir(parents=True)
    (folder / "proposals_decision.json").write_text(json.dumps({"cycle": "200013"}))
    assert crs._suite_quote_agreement_unbound(tmp_path) == []


def test_a_count_is_compared_by_value(tmp_path):
    cited = _suite(tmp_path, "200014", {"failed": 0.0})
    _doc(tmp_path, "200014", {"failed": 0}, cited)
    assert crs._suite_quote_agreement_unbound(tmp_path) == []

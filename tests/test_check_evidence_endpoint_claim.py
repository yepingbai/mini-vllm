"""A36: the endpoint sentence above the trend table is bound to its measurement.

``CHAIN_NOTE`` tells the reader the cumulative chain product is not an end-to-end
number and offers gate ``204001`` as the one run that measured the base against
the tip.  That sentence is prose, and ``tests/test_chain_label.py`` re-asserts
the same literals, so it pins the note to itself: if the measurement moved and
only the note moved with it, nothing would notice.  A36 reads the rendered
``PERF_TREND.md`` line, the gate's ``endpoint_ab.comparison.json`` and the
record's ``endpoint_ab`` block, and requires the three to agree.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402

LINE = ("- \u7d2f\u8ba1 accepted \u500d\u6570\uff08\u51e0\u4f55\u94fe\u4e58\uff0c\u975e\u7aef\u5230\u7aef\uff09\uff1a"
        "**2.837\u00d7**\u2014\u2014 8 \u7248\u9010\u8f6e\u540c\u8f6e ABBA \u6bd4\u503c\u8fde\u4e58\uff0c"
        "\u975e\u7aef\u5230\u7aef A/B\uff1b\u7aef\u70b9\u5b9e\u6d4b 2.01\u00d7"
        "\uff0895% CI 1.90\u20132.11\uff0cgates/204001\uff09")


def _tree(tmp_path, line=LINE, perf_index=2.012745528379215,
          chain_ratio=2.012745528379215, ci95=(1.903, 2.107),
          kind="gate_comparison",
          candidate="b5cb80b639c78331824ca7b0deb282f4b3372e75"):
    root = tmp_path / "benchmarks"
    gdir = root / "results" / "gates" / "204001"
    gdir.mkdir(parents=True)
    (root / "results" / "PERF_TREND.md").write_text(
        "# mini-vllm\n\n## \u6458\u8981\n\n" + line + "\n", encoding="utf-8")
    (gdir / "endpoint_ab.comparison.json").write_text(json.dumps({
        "kind": kind, "perf_index": perf_index,
        "candidate": {"sha": candidate},
    }))
    (gdir / "no_gate.json").write_text(json.dumps({
        "endpoint_ab": {"chain_ratio": chain_ratio, "ci95": list(ci95),
                        "candidate_sha": candidate},
    }))
    return root


def _scan(tree):
    rep, counts = [], []
    ce.check_endpoint_claim(rep, counts, root=str(Path(tree).parent))
    return rep, counts


def test_matching_sentence_passes(tmp_path):
    rep, counts = _scan(_tree(tmp_path))
    assert rep == []
    assert counts == [3, 7, 7, 0]


def test_quoted_ratio_is_compared_with_the_measurement_not_the_record(tmp_path):
    """The record restates 2.012; the sentence must follow the comparison file."""
    rep, _ = _scan(_tree(
        tmp_path, line=LINE.replace("2.01\u00d7", "2.02\u00d7"),
        perf_index=2.0249))
    # 2.02 now rounds from the measurement, so only the record's own restatement
    # of 2.012 is left disagreeing -- that is the case A36 must still catch.
    assert [r["check"] for r in rep] == ["A36-endpoint-claim-drift"]
    assert "restated" in rep[0]["msg"]


def test_a_record_restatement_that_drifts_is_caught(tmp_path):
    rep, _ = _scan(_tree(tmp_path, chain_ratio=2.112745528379215))
    assert [r["check"] for r in rep] == ["A36-endpoint-claim-drift"]
    assert "chain_ratio restates" in rep[0]["msg"]


def test_interval_endpoints_are_not_free_text(tmp_path):
    rep, _ = _scan(_tree(
        tmp_path, line=LINE.replace("1.90", "1.85").replace("2.11", "2.15")))
    assert [r["check"] for r in rep] == ["A36-endpoint-claim-drift"]
    assert "lower bound" in rep[0]["msg"] and "upper bound" in rep[0]["msg"]


def test_an_interval_that_does_not_bracket_the_measurement_is_caught(tmp_path):
    rep, _ = _scan(_tree(tmp_path, ci95=(1.60, 1.90)))
    assert [r["check"] for r in rep] == ["A36-endpoint-claim-drift"]
    assert "not inside its own ci95" in rep[0]["msg"]


def test_the_sentence_cannot_cite_a_run_that_is_not_a_gate(tmp_path):
    rep, _ = _scan(_tree(tmp_path, kind="smoke"))
    assert [r["check"] for r in rep] == ["A36-endpoint-claim-drift"]
    assert "not a gate comparison" in rep[0]["msg"]


def test_a_missing_citation_is_an_error_not_a_silent_pass(tmp_path):
    tree = _tree(tmp_path)
    repo = tmp_path
    (repo / "benchmarks" / "results" / "gates" / "204001" / "endpoint_ab.comparison.json").unlink()
    rep, counts = _scan(tree)
    assert [r["check"] for r in rep] == ["A36-endpoint-claim-unreadable"]
    assert counts[3] == 1


def test_a_trend_without_the_sentence_is_left_alone(tmp_path):
    tree = _tree(tmp_path, line="- \u7d2f\u8ba1 accepted \u500d\u6570\uff1a**2.837\u00d7**")
    rep, counts = _scan(tree)
    assert rep == []
    assert counts[0] == 0

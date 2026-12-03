"""A41: a frozen version's dashboard against the archive rows it summarises."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check_evidence as ce  # noqa: E402


REASON_A = ("A release-safety round: whether the frozen page prints the row's own prose twice, the body truncated at one hundred and fifty characters and the title whole.")
REASON_B = "unmeasured: no gate was run, so the row records no index"

ROW_A = {"run_id": "211111", "created_at": "2026-12-01T00:00:00+0800",
         "decision": "accepted", "perf_index": 1.0503, "reason": REASON_A,
         "accuracy": {"exact": 12, "total": 12},
         "metrics": {
             "decode_b1": {"baseline": {"primary_tok_s": 15.2, "primary_tok_s_cv": 0.027},
                           "candidate": {"primary_tok_s": 15.4, "primary_tok_s_cv": 0.011},
                           "ratio_tok_s": 1.013},
             "decode_b8": {"baseline": {"primary_tok_s": 70.5, "primary_tok_s_cv": 0.004},
                           "candidate": {"primary_tok_s": 70.4, "primary_tok_s_cv": 0.005},
                           "ratio_tok_s": 0.995},
             "prefill_512": {"baseline": {"ttft_p50_ms": 1353.0, "ttft_cv": 0.003},
                             "candidate": {"ttft_p50_ms": 1360.0, "ttft_cv": 0.002}}}}

ROW_B = {"run_id": "200001", "created_at": "2026-11-30T23:00:00+0800",
         "decision": "rejected", "perf_index": None, "reason": REASON_B}

CYCLE_A = ('<tr id="cycle-211111" class="row accepted" data-decision="accepted"><td class="num">2</td><td class="num ok">1.050</td><td class="num"><span class="muted">15.2</span> → <span class="up">15.4</span></td><td class="num"><span class="muted">70.5</span> → <span class="down">70.4</span></td><td class="num"><span class="muted">1353</span> → <span class="down">1360</span></td><td class="num ">2.7%</td><td class="num">12/12</td><td class="reason" title="' + REASON_A + '">' + REASON_A[:150] + '…</td></tr>')
CYCLE_B = ('<tr id="cycle-200001" class="row rejected" data-decision="rejected"><td class="num">1</td><td class="num na">—</td><td class="num">—</td><td class="num">—</td><td class="num">—</td><td class="num ">—</td><td class="num na">—</td><td class="reason" title="' + REASON_B + '">' + REASON_B + '</td></tr>')

PAGE = ('<span class="badge">211111 · \u00d71.0503 · 截至第 2 轮</span>'
        '<div class="kpi-label">\u5408\u5165 / \u603b\u8f6e\u6b21</div>'
        '<div class="kpi-value">1 / 2</div>'
        '<div class="kpi-label">\u7d2f\u8ba1\u94fe\u4e58\uff08\u975e\u7aef\u5230\u7aef\uff09</div>'
        '<div class="kpi-value">1.050\u00d7</div>'
        '<table><tbody>' + CYCLE_A + CYCLE_B + '</tbody></table>')


def _scan(tmp_path, page=None):
    base = tmp_path / "repo" / "benchmarks"
    vdir = base / "results" / "versions" / "v001"
    vdir.mkdir(parents=True)
    ledger = base / "ledger"
    ledger.mkdir()
    (ledger / "211111.json").write_text(json.dumps(ROW_A))
    (ledger / "200001.json").write_text(json.dumps(ROW_B))
    (vdir / "dashboard.html").write_text(page if page is not None else PAGE)
    rep, counts = [], []
    ce.check_version_dashboard(rep, [str(base / "results" / "gates" / "1")], counts)
    return rep, counts


def test_the_writers_own_page_passes(tmp_path):
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 26, 26, 0]


def test_a_gate_index_the_row_never_measured_is_caught(tmp_path):
    rep, _ = _scan(tmp_path, page=PAGE.replace('class="num na">\u2014<',
                                               'class="num na">1.004<'))
    assert [r["check"] for r in rep] == ["A41-version-dashboard-drift"]
    assert "measured no gate index" in rep[0]["msg"]


def test_an_accuracy_cell_the_row_contradicts_is_caught(tmp_path):
    rep, counts = _scan(tmp_path, page=PAGE.replace("12/12", "11/12"))
    assert [r["check"] for r in rep] == ["A41-version-dashboard-drift"]
    assert "accuracy" in rep[0]["msg"] and counts == [1, 26, 25, 0]


def test_a_cv_cell_the_rows_own_cases_contradict_is_caught(tmp_path):
    rep, counts = _scan(tmp_path, page=PAGE.replace("2.7%", "7.2%"))
    assert [r["check"] for r in rep] == ["A41-version-dashboard-drift"]
    assert "CV" in rep[0]["msg"] and counts == [1, 26, 25, 0]


def test_a_case_cell_the_row_did_not_measure_is_caught(tmp_path):
    rep, counts = _scan(tmp_path, page=PAGE.replace("15.2", "15.1"))
    assert [r["check"] for r in rep] == ["A41-version-dashboard-drift"]
    assert "decode_b1" in rep[0]["msg"] and counts == [1, 26, 25, 0]


def test_an_arrow_coloured_against_its_own_ratio_is_caught(tmp_path):
    rep, _ = _scan(tmp_path, page=PAGE.replace(
        '<span class="down">70.4</span>', '<span class="up">70.4</span>'))
    assert [r["check"] for r in rep] == ["A41-version-dashboard-drift"]
    assert "decode_b8" in rep[0]["msg"]


def test_a_row_numbered_against_the_archive_order_is_caught(tmp_path):
    rep, counts = _scan(tmp_path, page=PAGE.replace('<td class="num">2</td><td class="num ok">1.050</td>',
                                                    '<td class="num">5</td><td class="num ok">1.050</td>'))
    assert [r["check"] for r in rep] == ["A41-version-dashboard-drift"]
    assert "numbered" in rep[0]["msg"] and counts == [1, 26, 25, 0]


def test_a_reason_body_that_is_not_the_rows_own_prefix_is_caught(tmp_path):
    rep, counts = _scan(tmp_path, page=PAGE.replace("A release-safety round", "A perf round"))
    assert [r["check"] for r in rep] == ["A41-version-dashboard-drift"]
    assert "reason" in rep[0]["msg"] and counts == [1, 26, 24, 0]


def test_a_reason_title_that_dropped_the_full_text_is_caught(tmp_path):
    rep, _ = _scan(tmp_path, page=PAGE.replace(
        'title="' + REASON_A + '"', 'title="' + REASON_A[:150] + '"'))
    assert [r["check"] for r in rep] == ["A41-version-dashboard-drift"]
    assert "reason title" in rep[0]["msg"]


def test_a_cv_over_the_frozen_ceiling_must_be_marked_bad(tmp_path):
    rep, counts = _scan(tmp_path, page=PAGE.replace('<td class="num ">2.7%</td>',
                                                    '<td class="num bad">2.7%</td>'))
    assert [r["check"] for r in rep] == ["A41-version-dashboard-drift"]
    assert "class 'bad'" in rep[0]["msg"]


def test_a_row_whose_decision_moved_is_caught(tmp_path):
    rep, _ = _scan(tmp_path, page=PAGE.replace('class="row accepted" data-decision="accepted"',
                                               'class="row rejected" data-decision="rejected"'))
    assert [r["check"] for r in rep] == ["A41-version-dashboard-drift"]
    assert "row class" in rep[0]["msg"] and "data-decision" in rep[0]["msg"]


def test_a_summary_that_does_not_match_its_own_body_is_caught(tmp_path):
    rep, _ = _scan(tmp_path, page=PAGE.replace("1.050\u00d7", "1.097\u00d7"))
    assert [r["check"] for r in rep] == ["A41-version-dashboard-drift"]
    assert "cumulative chain" in rep[0]["msg"]


def test_a_page_listing_a_row_the_archive_lost_is_unreadable(tmp_path):
    rep, counts = _scan(tmp_path, page=PAGE.replace("cycle-200001", "cycle-299999"))
    assert rep == []
    assert counts == [0, 0, 0, 1]

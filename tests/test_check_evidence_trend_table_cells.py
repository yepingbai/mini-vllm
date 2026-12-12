"""A208 -- every number a trend table row prints must be its ledger row's."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _ledger(tmp_path, run_id, decision="accepted", index=1.0969167441521719,
            created="2026-11-30T00:55:53+0800", metrics=True, exact=12, total=12):
    led = tmp_path / "benchmarks" / "ledger"
    led.mkdir(parents=True, exist_ok=True)
    row = {"run_id": run_id, "decision": decision, "perf_index": index,
           "created_at": created, "accuracy": {"exact": exact, "total": total}}
    if metrics:
        row["metrics"] = {
            "decode_b1": {"baseline": {"primary_tok_s": 5.447051556022358},
                          "candidate": {"primary_tok_s": 5.50108804930078}},
            "decode_b8": {"baseline": {"decode_tok_s": 29.69353691994182},
                          "candidate": {"decode_tok_s": 38.21000000000001}},
            "prefill_512": {"baseline": {"ttft_p50_ms": 1409.41},
                            "candidate": {"ttft_p50_ms": 1387.74}},
        }
    (led / (run_id + ".json")).write_text(json.dumps(row), encoding="utf-8")


def _line(n, run_id, decision="accepted", index="1.097",
          created="2026-11-30T00:55:53", acc="12/12",
          b1="5.45 \u2192 5.50", b8="29.69 \u2192 38.21", pre="1409 \u2192 1388"):
    return "| %d | `%s` | %s | %s | %s | %s | %s | %s | %s | perf_index=%s |" % (
        n, run_id, created, decision, index, b1, b8, pre, acc, index)


def _page(tmp_path, rows):
    results = tmp_path / "benchmarks" / "results"
    results.mkdir(parents=True, exist_ok=True)
    head = ["# mini-vllm CPU 性能变化曲线", "", "## 轮次明细", "",
            "| # | run_id | 时间 | 决策 | perf_index | B1 tok/s (base\u2192cand) "
            "| B8 tok/s (base\u2192cand) | prefill ms (base\u2192cand) | 精度 | 原因 |",
            "| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |"]
    (results / "PERF_TREND.md").write_text("\n".join(head + rows) + "\n", encoding="utf-8")


def _scan(tmp_path):
    (tmp_path / "benchmarks" / "ledger").mkdir(parents=True, exist_ok=True)
    rep = []
    counts = []
    ce.check_trend_table_cells(rep, [str(tmp_path / "benchmarks" / "ledger")], counts)
    return rep, counts


def _clean(tmp_path):
    _ledger(tmp_path, "r1")
    _page(tmp_path, [_line(1, "r1")])


def test_a_table_that_agrees_is_clean(tmp_path):
    _clean(tmp_path)
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [1, 1, 7, 0]


def test_a_stale_decision_fires(tmp_path):
    _clean(tmp_path)
    _page(tmp_path, [_line(1, "r1", decision="rejected")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 7, 1]
    assert rep[0]["check"] == "A208-trend-cells"
    assert rep[0]["level"] == "WARN"
    assert "decision 'rejected' is not the row's 'accepted'" in rep[0]["msg"]


def test_a_stale_perf_index_fires(tmp_path):
    _clean(tmp_path)
    _page(tmp_path, [_line(1, "r1", index="1.096")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 7, 1]
    assert "perf_index '1.096' is not the row's 1.097" in rep[0]["msg"]


def test_a_index_printed_where_the_row_has_none_fires(tmp_path):
    _ledger(tmp_path, "r1", decision="rejected", index=None, metrics=False,
            exact=None, total=None)
    _page(tmp_path, [_line(1, "r1", decision="rejected", index="1.000",
                           acc="None/None", b1="\u2014 \u2192 \u2014",
                           b8="\u2014 \u2192 \u2014", pre="\u2014 \u2192 \u2014")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 7, 1]
    assert "perf_index '1.000' is printed but the row carries none" in rep[0]["msg"]


def test_a_row_without_metrics_must_print_dashes(tmp_path):
    _ledger(tmp_path, "r1", decision="rejected", index=1.0, metrics=False)
    _page(tmp_path, [_line(1, "r1", decision="rejected", index="1.000",
                           acc="12/12", b1="4.00 \u2192 4.10",
                           b8="\u2014 \u2192 \u2014", pre="\u2014 \u2192 \u2014")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 7, 1]
    assert "decode_b1 cell '4.00 \u2192 4.10' is not the row's '\u2014 \u2192 \u2014'" in rep[0]["msg"]


def test_a_shifted_timestamp_fires(tmp_path):
    _clean(tmp_path)
    _page(tmp_path, [_line(1, "r1", created="2026-11-30T00:55:54")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 7, 1]
    assert "timestamp '2026-11-30T00:55:54'" in rep[0]["msg"]


def test_a_stale_accuracy_cell_fires(tmp_path):
    _clean(tmp_path)
    _page(tmp_path, [_line(1, "r1", acc="11/12")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 7, 1]
    assert "accuracy '11/12' is not the row's '12/12'" in rep[0]["msg"]


def test_a_stale_decode_b8_pair_fires(tmp_path):
    _clean(tmp_path)
    _page(tmp_path, [_line(1, "r1", b8="29.69 \u2192 37.21")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 7, 1]
    assert "decode_b8 cell '29.69 \u2192 37.21' is not the row's '29.69 \u2192 38.21'" in rep[0]["msg"]


def test_prefill_is_printed_in_whole_milliseconds(tmp_path):
    _clean(tmp_path)
    _page(tmp_path, [_line(1, "r1", pre="1409.41 \u2192 1387.74")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 1, 7, 1]
    assert "prefill_512 cell '1409.41 \u2192 1387.74' is not the row's '1409 \u2192 1388'" in rep[0]["msg"]


def test_a_row_naming_no_ledger_entry_fires(tmp_path):
    _clean(tmp_path)
    _page(tmp_path, [_line(1, "r9")])
    rep, counts = _scan(tmp_path)
    assert counts == [1, 0, 1, 1]
    assert "row `r9` names a run the ledger does not hold" in rep[0]["msg"]


def test_a_page_without_rows_is_skipped(tmp_path):
    _ledger(tmp_path, "r1")
    _page(tmp_path, [])
    rep, counts = _scan(tmp_path)
    assert rep == []
    assert counts == [0, 0, 0, 0]


def test_only_the_drifting_row_is_counted(tmp_path):
    _ledger(tmp_path, "r1")
    _ledger(tmp_path, "r2", decision="rejected", index=1.0, metrics=False,
            exact=None, total=None)
    _page(tmp_path, [_line(1, "r1"),
                     _line(2, "r2", decision="rejected", index="1.000", acc="None/None",
                           b1="\u2014 \u2192 \u2014", b8="\u2014 \u2192 \u2014",
                           pre="\u2014 \u2192 \u2014"),
                     _line(3, "r1", decision="inconclusive")])
    rep, counts = _scan(tmp_path)
    assert counts == [3, 3, 21, 1]
    assert len(rep) == 1
    assert "`r1`: decision 'inconclusive'" in rep[0]["msg"]

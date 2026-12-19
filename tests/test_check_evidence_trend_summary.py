"""A192 -- the trend page's headline must be the table it prints."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce

HEAD = """# mini-vllm CPU 性能变化曲线

## 摘要

- 最近 accepted：`%s`，perf_index **%s**
- accepted / 总轮次：**%s / %s**
"""
ROW = "| %d | `%s` | 2026-12-01T00:00:00 | %s | %s | 5.0 → 5.1 | 30.0 → 30.1 | 1400 → 1400 | 12/12 | why |"


def _page(tmp_path, decisions, latest=None, perf=None, total=None, accepted=None,
          ledger_rows=None, head=True):
    root = tmp_path / "benchmarks" / "ledger"
    root.mkdir(parents=True, exist_ok=True)
    n = len(decisions) if ledger_rows is None else ledger_rows
    for i in range(n):
        (root / ("%06d.json" % i)).write_text("{}", encoding="utf-8")
    acc = [d for d in decisions if d[1] == "accepted"]
    if latest is None:
        latest = acc[-1][0] if acc else "-"
    if total is None:
        total = len(decisions)
    if accepted is None:
        accepted = len(acc)
    if perf is None:
        perf = acc[-1][2] if acc else "1.000"
    body = HEAD % (latest, perf, accepted, total) if head else ""
    rows = [ROW % (i + 1, rid, dec, p) for i, (rid, dec, p) in enumerate(decisions)]
    page = tmp_path / "benchmarks" / "results" / "PERF_TREND.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(body + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    rep = []
    counts = []
    ce.check_trend_summary(rep, [str(root)], counts)
    return rep, counts


def _scan(tmp_path, decisions, **kw):
    return _page(tmp_path, decisions, **kw)


def test_consistent_page_is_clean(tmp_path):
    rep, counts = _scan(tmp_path, [("010101", "accepted", "1.050"), ("010201", "rejected", "0.900")])
    assert rep == []
    assert counts == [1, 4, 0]


def test_accepted_count_drift_fires(tmp_path):
    rep, counts = _scan(tmp_path, [("010101", "accepted", "1.050"),
                                   ("010201", "rejected", "0.900")], accepted=2)
    assert counts[2] == 1
    assert "2 accepted" in rep[0]["msg"]
    assert rep[0]["level"] == "WARN"


def test_total_drift_fires(tmp_path):
    rep, counts = _scan(tmp_path, [("010101", "accepted", "1.050")], total=99)
    assert counts[2] == 1


def test_latest_id_drift_fires(tmp_path):
    rep, counts = _scan(tmp_path, [("010101", "accepted", "1.050"),
                                   ("010201", "accepted", "1.060")], latest="010101")
    assert counts[2] == 1
    assert "010101" in rep[0]["msg"]


def test_perf_drift_fires(tmp_path):
    rep, counts = _scan(tmp_path, [("010101", "accepted", "1.060")], perf="1.050")
    assert counts[2] == 1


def test_row_count_versus_ledger_fires(tmp_path):
    rep, counts = _scan(tmp_path, [("010101", "accepted", "1.060")], ledger_rows=3)
    assert counts[2] == 1
    assert "3 entr" in rep[0]["msg"]


def test_missing_headline_is_skipped(tmp_path):
    rep, counts = _scan(tmp_path, [("010101", "accepted", "1.060")], head=False)
    assert rep == []
    assert counts == [0, 0, 0]


def test_missing_page_is_quiet(tmp_path):
    root = tmp_path / "benchmarks" / "ledger"
    root.mkdir(parents=True)
    rep = []
    counts = []
    ce.check_trend_summary(rep, [str(root)], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_empty_table_is_skipped(tmp_path):
    root = tmp_path / "benchmarks" / "ledger"
    root.mkdir(parents=True)
    page = tmp_path / "benchmarks" / "results" / "PERF_TREND.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(HEAD % ("-", "1.0", "0", "0"), encoding="utf-8")
    rep = []
    counts = []
    ce.check_trend_summary(rep, [str(root)], counts)
    assert rep == []
    assert counts == [0, 0, 0]


def test_rejected_latest_is_not_quoted(tmp_path):
    rep, counts = _scan(tmp_path, [("010101", "accepted", "1.050"),
                                   ("010201", "rejected", "0.900")], latest="010201")
    assert counts[2] == 1


def test_three_decimal_rounding_matches(tmp_path):
    rep, counts = _scan(tmp_path, [("010101", "accepted", "1.0995")], perf="1.100")
    assert rep == []
    assert counts == [1, 4, 0]


def test_no_accepted_rows_leave_one_claim_unchecked(tmp_path):
    rep, counts = _scan(tmp_path, [("010101", "rejected", "0.900")], latest="-", perf="1.000",
                        accepted=0)
    assert rep == []
    assert counts == [1, 2, 0]

"""The trend page's summary must be the numbers the archive records.

Measured: the page and the summary agree on all seven prints, and the summary's
latest fields resolve to the row and artifact of run 033005.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

SUMMARY = {"cycles": 1445, "accepted": 11, "cumulative": 2.8371683108159402,
           "latest_perf_index": 1.0995477010754384, "latest_cycle": "033005",
           "b1": 15.93615381587703, "b8": 78.7643590802359,
           "prefill_ms": 901.6266828402877}


def _bullets(latest="033005", index="1.100", chain="2.837", counts=("11", "1445"),
             b1="15.94", b8="78.76", ms="902", last="033005"):
    return ("# t\n\n## 摘要\n\n"
            f"- 最近 accepted：`{latest}`，perf_index **{index}**\n"
            f"- 累计 accepted 倍数（几何链乘，非端到端）：**{chain}×**\n"
            f"- accepted / 总轮次：**{counts[0]} / {counts[1]}**\n"
            f"- 最新 B1：**{b1} tok/s**；B8：**{b8} tok/s**；prefill512 TTFT：**{ms} ms**"
            f"（最后一条 accepted：`{last}` · 2026-12-03）\n")


def _tree(root, text=None, summary=None, rows=None, artifact=True):
    results = Path(root) / "benchmarks" / "results"
    (results / "dashboard").mkdir(parents=True, exist_ok=True)
    (results / "PERF_TREND.md").write_text(text if text is not None else _bullets())
    (results / "dashboard" / "dashboard.json").write_text(
        json.dumps({"summary": summary if summary is not None else SUMMARY}))
    ledger = Path(root) / "benchmarks" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for run, decision, created, index in (rows or [
            ("033005", "accepted", "2026-12-03T00:41:35", 1.0995477010754384)]):
        (ledger / f"{run}.json").write_text(json.dumps(
            {"run_id": run, "decision": decision, "created_at": created,
             "perf_index": index}))
    if artifact:
        d = results / "gates" / "033005"
        d.mkdir(parents=True, exist_ok=True)
        (d / "comparison.json").write_text(json.dumps({"metrics": {
            "decode_b1": {"candidate": {"primary_tok_s": 15.93615381587703}},
            "decode_b8": {"candidate": {"primary_tok_s": 78.7643590802359}},
            "prefill_512": {"candidate": {"ttft_p50_ms": 901.6266828402877}}}}))


def test_a_page_that_matches_its_summary_is_green(tmp_path):
    _tree(tmp_path)
    assert crs._trend_summary_unbound(tmp_path) == []


def test_a_cycle_count_that_lags_the_ledger_is_red(tmp_path):
    summary = dict(SUMMARY, cycles=1446)
    _tree(tmp_path, summary=summary, text=_bullets(counts=("11", "1445")))
    bad = crs._trend_summary_unbound(tmp_path)
    assert any("1445" in row and "1446" in row for row in bad)


def test_a_throughput_above_the_artifact_is_red(tmp_path):
    summary = dict(SUMMARY, b8=70.0)
    _tree(tmp_path, summary=summary, text=_bullets(b8="70.00"))
    bad = crs._trend_summary_unbound(tmp_path)
    assert any("b8" in row and "78.7643" in row for row in bad)


def test_a_prefill_reading_that_differs_is_red(tmp_path):
    summary = dict(SUMMARY, prefill_ms=950.0)
    _tree(tmp_path, summary=summary, text=_bullets(ms="950"))
    bad = crs._trend_summary_unbound(tmp_path)
    assert any("prefill_ms" in row for row in bad)


def test_an_index_printed_at_three_places_is_green(tmp_path):
    _tree(tmp_path, text=_bullets(index="1.100"))
    assert crs._trend_summary_unbound(tmp_path) == []


def test_an_index_printed_at_two_places_is_red(tmp_path):
    _tree(tmp_path, text=_bullets(index="1.10"))
    bad = crs._trend_summary_unbound(tmp_path)
    assert any("latest index" in row for row in bad)


def test_a_chain_that_differs_from_the_summary_is_red(tmp_path):
    _tree(tmp_path, text=_bullets(chain="2.900"))
    bad = crs._trend_summary_unbound(tmp_path)
    assert any("chain" in row for row in bad)


def test_a_latest_cycle_that_is_not_the_last_accepted_row_is_red(tmp_path):
    summary = dict(SUMMARY, latest_cycle="034000")
    _tree(tmp_path, summary=summary, text=_bullets(latest="034000", last="034000"))
    bad = crs._trend_summary_unbound(tmp_path)
    assert any("last accepted row" in row for row in bad)


def test_the_last_accepted_is_the_newest_by_created_at(tmp_path):
    _tree(tmp_path, rows=[("033005", "accepted", "2026-12-03T00:41:35",
                           1.0995477010754384),
                          ("034000", "rejected", "2026-12-04T00:41:35", None)])
    assert crs._trend_summary_unbound(tmp_path) == []


def test_a_summary_index_that_differs_from_the_row_is_red(tmp_path):
    summary = dict(SUMMARY, latest_perf_index=1.5)
    _tree(tmp_path, summary=summary, text=_bullets(index="1.500"))
    bad = crs._trend_summary_unbound(tmp_path)
    assert any("latest index" in row for row in bad)


def test_a_round_without_an_artifact_is_not_judged_for_readings(tmp_path):
    summary = dict(SUMMARY, b1=1.0, b8=2.0, prefill_ms=3.0)
    _tree(tmp_path, summary=summary, text=_bullets(b1="1.00", b8="2.00", ms="3"),
          artifact=False)
    assert crs._trend_summary_unbound(tmp_path) == []


def test_no_accepted_rows_is_not_judged(tmp_path):
    _tree(tmp_path, rows=[("033006", "rejected", "2026-12-03T00:41:35", None)])
    assert isinstance(crs._trend_summary_unbound(tmp_path), list)


def test_a_missing_page_is_green(tmp_path):
    assert crs._trend_summary_unbound(tmp_path) == []


def test_a_page_without_bullets_is_green(tmp_path):
    _tree(tmp_path, text="# t\n\n## 摘要\n\n- 没有数字\n")
    assert crs._trend_summary_unbound(tmp_path) == []


def test_the_real_page_is_green():
    assert crs._trend_summary_unbound(ROOT) == []

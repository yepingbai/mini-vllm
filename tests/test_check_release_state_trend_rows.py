"""Every row of the trend table must be the ledger row it names.

Measured: 1328 rows, and every one names a ledger row with its own decision and
its own index.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import check_release_state as crs  # noqa: E402

HEADER = ("| # | run_id | 时间 | 决策 | perf_index | B1 tok/s (base→cand) | "
          "B8 tok/s (base→cand) | prefill ms (base→cand) | 精度 | 原因 |\n"
          "| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |\n")


def _row(run, decision="rejected", index="1.010", b1="16.77 → 17.30",
         b8="82.73 → 82.73", n=1):
    return (f"| {n} | `{run}` | 2026-12-19T08:03:13 | {decision} | {index} | {b1} | "
            f"{b8} | 901 → 901 | 12/12 | perf_index={index} |\n")


def _trend(root, rows):
    d = Path(root) / "benchmarks" / "results"
    d.mkdir(parents=True, exist_ok=True)
    (d / "PERF_TREND.md").write_text(HEADER + "".join(rows))


def _ledger(root, run, decision="rejected", index=1.0100):
    d = Path(root) / "benchmarks" / "ledger"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{run}.json").write_text(json.dumps(
        {"run_id": run, "decision": decision, "perf_index": index}))


def _comparison(root, run, b1=(16.7744, 17.3012), b8=(82.7321, 82.7300)):
    d = Path(root) / "benchmarks" / "results" / "gates" / run
    d.mkdir(parents=True, exist_ok=True)
    body = {"run_id": run, "metrics": {
        "decode_b1": {"baseline": {"primary_tok_s": b1[0]},
                      "candidate": {"primary_tok_s": b1[1]}},
        "decode_b8": {"baseline": {"primary_tok_s": b8[0]},
                      "candidate": {"primary_tok_s": b8[1]}}}}
    (d / "comparison.json").write_text(json.dumps(body))


def test_a_row_that_is_its_ledger_row_is_green(tmp_path):
    _ledger(tmp_path, "075232")
    _trend(tmp_path, [_row("075232")])
    assert crs._perf_trend_row_unbound(tmp_path) == []


def test_a_decision_that_hides_a_rejection_is_red(tmp_path):
    _ledger(tmp_path, "075233", decision="rejected")
    _trend(tmp_path, [_row("075233", decision="accepted")])
    bad = crs._perf_trend_row_unbound(tmp_path)
    assert len(bad) == 1 and "075233" in bad[0] and "accepted" in bad[0]


def test_an_index_above_the_ledger_is_red(tmp_path):
    _ledger(tmp_path, "075234", index=1.0210)
    _trend(tmp_path, [_row("075234", index="1.090")])
    bad = crs._perf_trend_row_unbound(tmp_path)
    assert len(bad) == 1 and "perf_index" in bad[0]


def test_the_index_is_compared_at_three_places(tmp_path):
    _ledger(tmp_path, "075235", index=1.01004)
    _trend(tmp_path, [_row("075235", index="1.010")])
    assert crs._perf_trend_row_unbound(tmp_path) == []


def test_a_row_with_no_ledger_row_is_red(tmp_path):
    _trend(tmp_path, [_row("075236")])
    bad = crs._perf_trend_row_unbound(tmp_path)
    assert len(bad) == 1 and "no ledger row" in bad[0]


def test_a_throughput_cell_above_the_artifact_is_red(tmp_path):
    _ledger(tmp_path, "075237")
    _comparison(tmp_path, "075237", b8=(82.7321, 82.7300))
    _trend(tmp_path, [_row("075237", b8="82.73 → 90.00")])
    bad = crs._perf_trend_row_unbound(tmp_path)
    assert len(bad) == 1 and "decode_b8" in bad[0] and "90.00" in bad[0]


def test_a_throughput_cell_is_compared_at_two_places(tmp_path):
    _ledger(tmp_path, "075238")
    _comparison(tmp_path, "075238", b1=(16.7744, 17.3012))
    _trend(tmp_path, [_row("075238", b1="16.77 → 17.30")])
    assert crs._perf_trend_row_unbound(tmp_path) == []


def test_a_baseline_cell_is_compared_too(tmp_path):
    _ledger(tmp_path, "075239")
    _comparison(tmp_path, "075239", b1=(16.7744, 17.3012))
    _trend(tmp_path, [_row("075239", b1="10.00 → 17.30")])
    bad = crs._perf_trend_row_unbound(tmp_path)
    assert len(bad) == 1 and "baseline" in bad[0]


def test_a_row_without_a_comparison_artifact_is_not_judged_for_cells(tmp_path):
    _ledger(tmp_path, "075240")
    _trend(tmp_path, [_row("075240", b8="1.00 → 2.00")])
    assert crs._perf_trend_row_unbound(tmp_path) == []


def test_cells_that_are_not_a_pair_are_not_judged(tmp_path):
    _ledger(tmp_path, "075241")
    _comparison(tmp_path, "075241")
    _trend(tmp_path, [_row("075241", b1="—", b8="82.73 → 82.73")])
    assert crs._perf_trend_row_unbound(tmp_path) == []


def test_the_header_is_not_a_row(tmp_path):
    _ledger(tmp_path, "075242")
    _trend(tmp_path, [_row("075242")])
    assert crs._perf_trend_row_unbound(tmp_path) == []


def test_a_missing_trend_table_is_green(tmp_path):
    _ledger(tmp_path, "075243")
    assert crs._perf_trend_row_unbound(tmp_path) == []


def test_every_bad_row_is_named(tmp_path):
    _ledger(tmp_path, "075244", decision="rejected")
    _ledger(tmp_path, "075245", decision="rejected")
    _trend(tmp_path, [_row("075244", decision="accepted", n=1),
                      _row("075245", index="2.000", n=2)])
    bad = crs._perf_trend_row_unbound(tmp_path)
    assert len(bad) == 2 and "075244" in bad[0] and "075245" in bad[1]


def test_a_row_naming_no_run_is_not_judged(tmp_path):
    _trend(tmp_path, ["| 1 | 075246 | 2026-12-19T08:03:13 | rejected | 1.010 | "
                      "1.00 → 2.00 | 1.00 → 2.00 | 901 → 901 | 12/12 | x |\n"])
    assert crs._perf_trend_row_unbound(tmp_path) == []


def test_the_real_table_is_green():
    assert crs._perf_trend_row_unbound(ROOT) == []

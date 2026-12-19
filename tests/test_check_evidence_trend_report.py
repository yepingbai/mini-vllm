"""A23: ``PERF_TREND.md`` must be a projection of the ledger, row for row.

``make_trend.py`` is the single writer of the trend report and
``prelease_publish`` refreshes it on every publish, but no arm read it back.  It
is the one page that shows the whole history at once, and every cell in it is a
formatted projection of a ledger row, so a stale or edited report looks exactly
like a correct one -- including its summary block.

A23 selects the ``| # | run_id | ...`` table by its header, requires one row per
ledger entry in the writer's order ``(created_at, run_id)``, and compares the
number, run_id, timestamp, decision (matched by prefix, because the writer may
append a canonical-disagreement suffix), ``perf_index`` (3dp), the B1/B8
``base -> cand`` pairs (2dp), the prefill pair (0dp) and the accuracy text.  The
summary block's ``accepted / total`` binds to the bundle count and the ledger row
count, its cumulative chain to the newest bundle's ``cumulative``, and its
"latest" B1/B8/prefill to the newest bundle's own case candidates -- that cell
means the newest *accepted* cycle, not the newest ledger row.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import check_evidence as ce  # noqa: E402

HEADER = ("| # | run_id | 时间 | 决策 | perf_index | B1 tok/s (base→cand) | "
          "B8 tok/s (base→cand) | prefill ms (base→cand) | 精度 | 原因 |\n"
          "| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |\n")


def _row(run_id="900001", decision="accepted", perf_index=1.097,
         b1=(15.10, 15.94), b8=(70.00, 78.76), prefill=(880.0, 901.63),
         accuracy=(12, 12)):
    return {
        "run_id": run_id,
        "created_at": "2026-12-03T00:55:53+0800",
        "decision": decision,
        "perf_index": perf_index,
        "accuracy": {"exact": accuracy[0], "total": accuracy[1]},
        "metrics": {
            "decode_b1": {"baseline": {"decode_tok_s": b1[0]},
                          "candidate": {"decode_tok_s": b1[1]}},
            "decode_b8": {"baseline": {"decode_tok_s": b8[0]},
                          "candidate": {"decode_tok_s": b8[1]}},
            "prefill_512": {"baseline": {"ttft_p50_ms": prefill[0]},
                            "candidate": {"ttft_p50_ms": prefill[1]}},
        },
    }


def _line(n, row, decision=None, perf_index=None, b1=None, b8=None,
          prefill=None, accuracy=None, run_id=None):
    decision = row["decision"] if decision is None else decision
    perf_index = row["perf_index"] if perf_index is None else perf_index
    b1 = (row["metrics"]["decode_b1"]["baseline"]["decode_tok_s"],
          row["metrics"]["decode_b1"]["candidate"]["decode_tok_s"]) if b1 is None else b1
    b8 = (row["metrics"]["decode_b8"]["baseline"]["decode_tok_s"],
          row["metrics"]["decode_b8"]["candidate"]["decode_tok_s"]) if b8 is None else b8
    pf = (row["metrics"]["prefill_512"]["baseline"]["ttft_p50_ms"],
          row["metrics"]["prefill_512"]["candidate"]["ttft_p50_ms"]) if prefill is None else prefill
    acc = (row["accuracy"]["exact"], row["accuracy"]["total"]) if accuracy is None else accuracy
    rid = row["run_id"] if run_id is None else run_id
    return (f"| {n} | `{rid}` | {row['created_at'][:19]} | {decision} | {perf_index:.3f} | "
            f"{b1[0]:.2f} → {b1[1]:.2f} | {b8[0]:.2f} → {b8[1]:.2f} | "
            f"{pf[0]:.0f} → {pf[1]:.0f} | {acc[0]}/{acc[1]} | reason text |")


def _report(rows=("row",), summary=("1 / 1", "1.500", "15.94", "78.76", "902")):
    pair, cum, b1, b8, pf = summary
    return (
        "# mini-vllm CPU 性能变化曲线\n\n## 摘要\n\n"
        "- 最近 accepted：`900001`，perf_index **1.097**\n"
        f"- 累计 accepted 倍数（几何链乘，非端到端）：**{cum}×**——note\n"
        f"- accepted / 总轮次：**{pair}**\n"
        f"- 最新 B1：**{b1} tok/s**；B8：**{b8} tok/s**；prefill512 TTFT：**{pf} ms**\n\n"
        "## 轮次明细\n\n" + HEADER + "\n".join(rows) + "\n"
    )


def _tree(tmp_path, rows=None, report=None, bundles=(("v900", 1.5),)) -> Path:
    root = tmp_path / "benchmarks"
    ledger = root / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    rows = rows if rows is not None else [_row()]
    for row in rows:
        (ledger / f"{row['run_id']}.json").write_text(json.dumps(row, indent=1))
    vroot = root / "results" / "versions"
    vroot.mkdir(parents=True, exist_ok=True)
    for name, cumulative in bundles:
        (vroot / name).mkdir(parents=True, exist_ok=True)
        (vroot / name / "manifest.json").write_text(json.dumps({
            "version": name, "cumulative": cumulative,
            "cases": {"decode_b1": {"candidate": 15.936},
                      "decode_b8": {"candidate": 78.764},
                      "prefill_512": {"candidate": 901.63}},
        }, indent=1))
    (root / "results").mkdir(parents=True, exist_ok=True)
    (root / "results" / "PERF_TREND.md").write_text(
        report if report is not None else _report(rows=[_line(1, rows[0])]))
    return root


def _scan(tree: Path):
    rep, counts = [], []
    ce.check_trend_report(rep, [str(tree)], counts)
    return rep, counts


def test_a_report_projected_from_the_ledger_is_bound(tmp_path):
    rep, counts = _scan(_tree(tmp_path))

    assert rep == []
    assert counts[0] == 1
    assert counts[1] == counts[2] and counts[1] > 5
    assert counts[3] == 0


def test_a_stale_perf_index_names_both_values(tmp_path):
    row = _row()
    report = _report(rows=[_line(1, row, perf_index=1.031)])

    rep, counts = _scan(_tree(tmp_path, report=report))

    assert counts[2] == counts[1] - 1
    assert len(rep) == 1
    assert rep[0]["check"] == "A23-trend-report-drift"
    assert "perf_index" in rep[0]["msg"]
    assert "1.031" in rep[0]["msg"] and "1.097" in rep[0]["msg"]


def test_a_stale_b8_pair_is_a_drift(tmp_path):
    row = _row()
    report = _report(rows=[_line(1, row, b8=(70.00, 74.50))])

    rep, _ = _scan(_tree(tmp_path, report=report))

    assert len(rep) == 1
    assert "decode_b8" in rep[0]["msg"]
    assert "74.50" in rep[0]["msg"] and "78.76" in rep[0]["msg"]


def test_a_row_naming_another_run_id_is_a_drift(tmp_path):
    row = _row()
    report = _report(rows=[_line(1, row, run_id="900999")])

    rep, _ = _scan(_tree(tmp_path, report=report))

    assert len(rep) == 1
    assert "run_id" in rep[0]["msg"]


def test_a_report_with_an_extra_row_is_unreadable(tmp_path):
    row = _row()
    report = _report(rows=[_line(1, row), _line(2, row)])

    rep, counts = _scan(_tree(tmp_path, report=report))

    assert counts[3] == 1
    assert counts[0] == 0
    assert len(rep) == 1
    assert rep[0]["level"] == "ERROR"
    assert rep[0]["check"] == "A23-trend-report-unreadable"
    assert "2 numbered row(s)" in rep[0]["msg"]
    assert "1 ledger entr" in rep[0]["msg"]


def test_a_wrapped_reason_cell_does_not_blind_the_arm(tmp_path):
    """A verbatim `reason` may contain newlines; the table wraps, the arm must not break.

    ``make_trend.py`` copies each ledger row's ``reason`` into its last cell, so
    a reason with real newlines spills into continuation lines that do not open
    with a pipe.  Breaking at the first such line is what left the arm with 1189
    readable rows against 1219 ledger entries on the real archive: it compared
    zero cells for the whole history and printed ``1 unreadable`` beside PASS.
    """
    first, second = _row(), _row(run_id="900002")
    wrapped = (f"| 1 | `{first['run_id']}` | {first['created_at'][:19]} | accepted | "
               f"1.097 | 15.10 → 15.94 | 70.00 → 78.76 | 880 → 902 | 12/12 | "
               f"evidence: the reason wraps\nonto a second line\nand a third |")
    report = _report(rows=[wrapped, _line(2, second, perf_index=1.031)])

    rep, counts = _scan(_tree(tmp_path, rows=[first, second], report=report))

    assert counts[0] == 1
    assert counts[3] == 0
    assert len(rep) == 1
    assert rep[0]["check"] == "A23-trend-report-drift"
    assert "perf_index" in rep[0]["msg"]
    assert "1.031" in rep[0]["msg"] and "1.097" in rep[0]["msg"]


def test_summary_accepted_and_total_bind_to_bundles_and_rows(tmp_path):
    row = _row()
    report = _report(rows=[_line(1, row)], summary=("2 / 9", "1.500", "15.94", "78.76", "902"))

    rep, _ = _scan(_tree(tmp_path, report=report))

    assert len(rep) == 1
    assert "summary accepted" in rep[0]["msg"] and "summary cycles" in rep[0]["msg"]


def test_summary_cumulative_binds_to_the_newest_bundle(tmp_path):
    row = _row()
    report = _report(rows=[_line(1, row)], summary=("1 / 1", "1.900", "15.94", "78.76", "902"))

    rep, _ = _scan(_tree(tmp_path, report=report))

    assert len(rep) == 1
    assert "summary cumulative" in rep[0]["msg"]
    assert "1.900" in rep[0]["msg"] and "1.500" in rep[0]["msg"]


def test_summary_latest_metrics_bind_to_the_newest_bundle(tmp_path):
    row = _row()
    report = _report(rows=[_line(1, row)], summary=("1 / 1", "1.500", "16.44", "82.38", "902"))

    rep, _ = _scan(_tree(tmp_path, report=report))

    assert len(rep) == 1
    assert "summary latest B1" in rep[0]["msg"] and "summary latest B8" in rep[0]["msg"]


def test_no_report_on_disk_is_not_counted(tmp_path):
    tree = _tree(tmp_path)
    (tree / "results" / "PERF_TREND.md").unlink()

    rep, counts = _scan(tree)

    assert rep == []
    assert counts == [0, 0, 0, 0]

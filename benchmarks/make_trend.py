"""Render the performance trend from the append-only ledger.

Usage::

    python benchmarks/make_trend.py
    python benchmarks/make_trend.py --out-dir /tmp/trend
    # writes PERF_TREND.md and figs/{perf_trend,perf_abs}.svg
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.make_dashboard import CHAIN_NOTE, load_cycles  # noqa: E402
from scripts import ledger_integrity  # noqa: E402
from benchmarks.make_report import line_chart  # noqa: E402

LEDGER = ROOT / "benchmarks" / "ledger"
RESULTS = ROOT / "benchmarks" / "results"
FIGS = RESULTS / "figs"


def load() -> list[dict]:
    # Same one integrity rule as the dashboard and the gate registry: a broken
    # row aborts the render instead of dropping its cycle from the trend.
    entries = ledger_integrity.load_entries(LEDGER)
    entries.sort(key=lambda e: (e.get("created_at") or "", e.get("run_id") or ""))
    # A ledger row is a *claim*: record_ledger copies the gate's own
    # ``passed`` into ``gates.G3_performance``, so the row's ``decision`` can
    # say "accepted" while the evidence it carries does not support it.  Every
    # other reader re-derives the verdict with the canonical predicate
    # (``make_dashboard.accepted_cycle``: G2/G3 true, G4/G1 not false, accuracy
    # passed, no failure_reasons, both sides present per case) -- the dashboard
    # summary, the versions/vNNN chain and ``check_release_state`` all do.  This
    # report used the raw string instead, so it could name a refused cycle as
    # 最近 accepted and multiply it into its own cumulative chain.  Read the
    # canonical record once and carry its verdict.
    canonical = {str(c.get("run_id") or ""): c for c in load_cycles(LEDGER)}
    for entry in entries:
        record = canonical.get(str(entry.get("run_id") or ""))
        entry["_accepted"] = bool(record and record.get("accepted"))
    return entries


def fmt(value, digits=3) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return str(value)


def pct(value) -> str:
    if value is None:
        return "—"
    return f"{float(value) * 100:.1f}%"


def metric(entry: dict, case: str, side: str, key: str):
    try:
        return entry["metrics"][case][side][key]
    except (KeyError, TypeError):
        return None


def throughput(entry: dict, case: str, side: str):
    """The one throughput definition this report plots: token->token, TTFT excluded.

    Every gate artifact records two numbers per case and side. ``decode_tok_s``
    measures the window from the batch's first emitted token to its last, so
    prefill/TTFT is outside the denominator. ``out_tok_s`` counts every output
    token over the whole wall clock, so it carries that first-token window
    inside it and is systematically smaller.

    Both sides of a case must be read with the same definition, otherwise the
    vertical gap between the two lines in the "Absolute decode throughput"
    figure silently contains the baseline's TTFT instead of a measured
    difference. ``out_tok_s`` is only the fallback for old records that carry
    no ``decode_tok_s`` at all.
    """
    return metric(entry, case, side, "decode_tok_s") or metric(entry, case, side, "out_tok_s")


def main(out_dir: Path | None = None) -> None:
    # ``--out-dir`` exists so ``prelease_publish.py --check`` can render the
    # report and its figures into a temp dir and byte-compare them; the default
    # keeps the module-level paths the tests monkeypatch.
    results = Path(out_dir) if out_dir is not None else RESULTS
    figs = results / "figs"
    entries = load()
    results.mkdir(parents=True, exist_ok=True)
    figs.mkdir(parents=True, exist_ok=True)

    accepted = [e for e in entries if e.get("_accepted") and e.get("perf_index")]
    cumulative = 1.0
    for entry in entries:
        if entry.get("_accepted") and entry.get("perf_index"):
            cumulative *= float(entry["perf_index"])
        entry["_cumulative"] = cumulative

    xs = list(range(1, len(entries) + 1))
    accepted_points = [
        (x, e.get("perf_index"))
        for x, e in zip(xs, entries)
        if e.get("_accepted") and e.get("perf_index")
    ]
    rejected_points = [
        (x, e.get("perf_index"))
        for x, e in zip(xs, entries)
        if not e.get("_accepted") and e.get("perf_index")
    ]
    perf_svg = line_chart(
        [
            {"name": "accepted", "points": accepted_points, "color": "#2a9d8f"},
            {"name": "rejected / inconclusive", "points": rejected_points, "color": "#c8553d"},
        ],
        xlabel="ledger row #",
        ylabel="perf_index (same-cycle baseline = 1.0)",
        title="mini-vllm CPU perf_index by ledger row (created_at order)",
        height=360,
    )
    (figs / "perf_trend.svg").write_text(perf_svg)

    b1_base = [throughput(e, "decode_b1", "baseline") for e in entries]
    b8_base = [throughput(e, "decode_b8", "baseline") for e in entries]
    b1_cand = [(x, throughput(e, "decode_b1", "candidate")) for x, e in zip(xs, entries)]
    b8_cand = [(x, throughput(e, "decode_b8", "candidate")) for x, e in zip(xs, entries)]
    b1_ref = [(x, v) for x, v in zip(xs, b1_base) if v]
    b8_ref = [(x, v) for x, v in zip(xs, b8_base) if v]
    abs_svg = line_chart(
        [
            {"name": "B1 candidate", "points": b1_cand, "color": "#2f6fb3"},
            {"name": "B1 baseline", "points": b1_ref, "color": "#9aa5b1"},
            {"name": "B8 candidate", "points": b8_cand, "color": "#2a9d8f"},
            {"name": "B8 baseline", "points": b8_ref, "color": "#c9b8a8"},
        ],
        xlabel="ledger row #",
        # ``throughput()`` plots ``decode_tok_s`` -- the TTFT-excluded window --
        # so the axis must not be labelled with ``out_tok_s`` ("output tok/s"),
        # the TTFT-inclusive key it only falls back to for old records.
        ylabel="decode tok/s (TTFT excluded)",
        title="Absolute decode throughput (B=1 / B=8)",
        height=360,
    )
    (figs / "perf_abs.svg").write_text(abs_svg)

    latest = accepted[-1] if accepted else None
    lines = [
        "# mini-vllm CPU 性能变化曲线",
        "",
        "> 自动生成，数据源 `benchmarks/ledger/*.json`（append-only，含失败轮次）。",
        "> 每轮都是同机、同模型、同线程的 ABBA 成对比较；`perf_index = 1.0` 表示与当轮 baseline 持平。",
        "",
        "## 摘要",
        "",
    ]
    if latest:
        lines += [
            f"- 最近 accepted：`{latest['run_id']}`，perf_index **{fmt(latest['perf_index'])}**",
            f"- 累计 accepted 倍数（几何链乘，非端到端）：**{fmt(cumulative)}×**——{len(accepted)} 版{CHAIN_NOTE}",
            f"- accepted / 总轮次：**{len(accepted)} / {len(entries)}**",
            f"- 最新 B1：**{fmt(metric(latest, 'decode_b1', 'candidate', 'decode_tok_s') or metric(latest, 'decode_b1', 'candidate', 'out_tok_s'), 2)} tok/s**；"
            f"B8：**{fmt(metric(latest, 'decode_b8', 'candidate', 'decode_tok_s') or metric(latest, 'decode_b8', 'candidate', 'out_tok_s'), 2)} tok/s**；"
            f"prefill512 TTFT：**{fmt(metric(latest, 'prefill_512', 'candidate', 'ttft_p50_ms'), 0)} ms**"
            # The trio is the *last accepted* row's candidate side, not the
            # current level: the anchor is 16 days old at this writing and the
            # same site's baselines now sit ~5% higher, which no row can
            # attribute because only the within-cycle ABBA ratio is controlled.
            # Naming the row and its date is the difference between a datum and
            # a claim about today.  Keep "最新 B1" contiguous: A23 triggers on
            # that literal and a label moved in front of it silently unbinds the
            # only arm watching this line.
            f"（最后一条 accepted：`{latest['run_id']}`"
            f"{' · ' + str(latest.get('created_at') or '')[:10] if latest.get('created_at') else ''}）",
        ]
    else:
        lines.append("- 还没有 accepted 轮次；下方曲线仅含 baseline 与失败轮次。")

    lines += [
        "",
        "## perf_index 曲线",
        "",
        "![perf trend](figs/perf_trend.svg)",
        "",
        "## 绝对吞吐曲线",
        "",
        "![absolute throughput](figs/perf_abs.svg)",
        "",
        "## 轮次明细",
        "",
        "| # | run_id | 时间 | 决策 | perf_index | B1 tok/s (base→cand) | B8 tok/s (base→cand) | prefill ms (base→cand) | 精度 | 原因 |",
        "| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for x, entry in zip(xs, entries):
        b1b = metric(entry, "decode_b1", "baseline", "decode_tok_s") or metric(entry, "decode_b1", "baseline", "out_tok_s")
        b1c = metric(entry, "decode_b1", "candidate", "decode_tok_s") or metric(entry, "decode_b1", "candidate", "out_tok_s")
        b8b = metric(entry, "decode_b8", "baseline", "decode_tok_s") or metric(entry, "decode_b8", "baseline", "out_tok_s")
        b8c = metric(entry, "decode_b8", "candidate", "decode_tok_s") or metric(entry, "decode_b8", "candidate", "out_tok_s")
        pfb = metric(entry, "prefill_512", "baseline", "ttft_p50_ms")
        pfc = metric(entry, "prefill_512", "candidate", "ttft_p50_ms")
        acc = entry.get("accuracy") if isinstance(entry.get("accuracy"), dict) else {}
        acc_text = f"{acc.get('exact')}/{acc.get('total')}"
        reason = (entry.get("reason") or "").replace("|", "\\|")
        # The column shows the row's claim, and says so when the canonical
        # predicate disagrees, so a rejected-but-claimed cycle is visible here
        # instead of being silently counted as accepted above.
        decision_text = str(entry.get("decision"))
        if decision_text == "accepted" and not entry.get("_accepted"):
            decision_text = "accepted（canonical 判定不通过）"
        lines.append(
            f"| {x} | `{entry.get('run_id')}` | {str(entry.get('created_at') or '')[:19]} | "
            f"{decision_text} | {fmt(entry.get('perf_index'))} | "
            f"{fmt(b1b, 2)} → {fmt(b1c, 2)} | {fmt(b8b, 2)} → {fmt(b8c, 2)} | "
            f"{fmt(pfb, 0)} → {fmt(pfc, 0)} | {acc_text} | {reason} |"
        )

    lines += [
        "",
        "## 读图规则",
        "",
        "- 横轴（`ledger row #`）与表格首列 `#` 是同一个坐标：`load()` 排序后的 1 基行下标（按 `created_at` 排序），不是 cycle 编号，也不是 `run_id`；两点相邻只说明台账行相邻，不说明两轮相隔一个 cycle——同一 cycle 可能占多行，也可能跳号；",
        "- 每个点都是**当轮** baseline 的比值，不是跨历史绝对值的比较；",
        "- 绿色为 accepted，红色为 rejected/inconclusive；失败轮次也保留，禁止只画成功点；",
        "- perf_index 的几何平均包含 B1、B8、prefill 三项，单项刷分会被其他项抵消；",
        "- 曲线的纵向跳变若伴随 CV>8%，该点标为 inconclusive，不能作为发版依据；",
        "- 累计倍数只乘 accepted 的 perf_index，用于看长期方向，不替代逐轮门禁。",
        "",
    ]
    (results / "PERF_TREND.md").write_text("\n".join(lines) + "\n")
    print(f"wrote {results / 'PERF_TREND.md'} ({len(entries)} ledger rows)")


def _cli(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="render PERF_TREND.md and figs/*.svg from the ledger")
    parser.add_argument("--out-dir", default="", help="write here instead of benchmarks/results")
    args = parser.parse_args(argv)
    main(Path(args.out_dir) if args.out_dir else None)
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())

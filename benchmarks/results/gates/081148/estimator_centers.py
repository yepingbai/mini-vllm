#!/usr/bin/env python3
"""Replay every archived gate and compare the two centres of the gate statistic.

For each archived gate the row-level `perf_index` is the geometric mean of the
three case ratios built from *pooled* samples (all `rounds x 2` passes per side
thrown in one pot, median, ratio).  The per-round `rounds[].perf_index` list is a
different statistic: take the median of those four numbers instead.  This script
recomputes both from disk and reports how far apart they are.

Reads only benchmarks/results/gates/*/comparison.json.  Writes one JSON file next
to itself.  No benchmark is run and no other path is touched.
"""
import json
import math
import pathlib
import statistics
import sys

CASES = (
    ("decode_b8", "ratio_tok_s"),
    ("decode_b1", "ratio_tok_s"),
    ("prefill_512", "ratio_ttft_base_over_candidate"),
)


def _geomean(values):
    return math.exp(sum(math.log(v) for v in values) / len(values))


def main() -> int:
    here = pathlib.Path(__file__).resolve()
    if len(sys.argv) > 1:
        gates = pathlib.Path(sys.argv[1]).resolve()
        if not gates.is_dir():
            print(f"not a directory: {gates}", file=sys.stderr)
            return 2
        return _report(gates)
    for parent in here.parents:
        if (parent / "benchmarks" / "results" / "gates").is_dir():
            gates = parent / "benchmarks" / "results" / "gates"
            break
    else:
        print("no benchmarks/results/gates above this script", file=sys.stderr)
        return 2
    return _report(gates)


def _report(gates) -> int:
    rows = []
    for path in sorted(gates.glob("*/comparison.json")):
        try:
            cmp = json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            print(f"skip {path.parent.name}: {exc}", file=sys.stderr)
            continue
        if cmp.get("kind") != "gate_comparison":
            continue
        rounds = cmp.get("rounds") or []
        if len(rounds) < 2 or not all("perf_index" in r for r in rounds):
            continue
        metrics = cmp.get("metrics") or {}
        ratios = [metrics.get(c, {}).get(key) for c, key in CASES]
        if any(r is None for r in ratios):
            continue
        pooled = _geomean(ratios)
        stored = cmp.get("perf_index")
        per_round = statistics.median([r["perf_index"] for r in rounds])
        rows.append(
            {
                "gate_dir": path.parent.name,
                "run_id": cmp.get("run_id"),
                "pooled_perf_index": pooled,
                "stored_perf_index": stored,
                "per_round_median": per_round,
                "delta_pp": 100.0 * (pooled - per_round),
                "abs_delta_pp": abs(100.0 * (pooled - per_round)),
                "pooled_over_bar": pooled >= 1.03,
                "per_round_over_bar": per_round >= 1.03,
                "verdict_flip": (pooled >= 1.03) != (per_round >= 1.03),
            }
        )

    worst_stored = max(
        rows, key=lambda r: abs(r["stored_perf_index"] - r["pooled_perf_index"])
    )
    deltas = sorted(r["abs_delta_pp"] for r in rows)
    p90 = deltas[min(int(0.90 * len(deltas)), len(deltas) - 1)]
    summary = {
        "gates": len(rows),
        "max_abs_delta_pp": deltas[-1],
        "mean_abs_delta_pp": sum(deltas) / len(deltas),
        "p90_abs_delta_pp": p90,
        "over_1pp": sum(1 for d in deltas if d > 1.0),
        "over_2pp": sum(1 for d in deltas if d > 2.0),
        "verdict_flips": sum(1 for r in rows if r["verdict_flip"]),
        "max_stored_vs_pooled_pp": abs(worst_stored["stored_perf_index"] - worst_stored["pooled_perf_index"]) * 100.0,
        "max_stored_vs_pooled_gate": worst_stored["gate_dir"],
        "flips": [
            {
                "gate_dir": r["gate_dir"],
                "run_id": r["run_id"],
                "pooled_perf_index": round(r["pooled_perf_index"], 6),
                "per_round_median": round(r["per_round_median"], 6),
                "over_1.03_column": "pooled" if r["pooled_over_bar"] else "per_round_median",
            }
            for r in rows
            if r["verdict_flip"]
        ],
    }
    out = {"summary": summary, "rows": rows}
    target = pathlib.Path(__file__).with_name("estimator_centers.json")
    target.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

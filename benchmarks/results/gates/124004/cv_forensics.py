"""Why does the per-cell CV rule fire on 46% of same-code draws?

Read-only forensics over the raw per-sample data that the gate already
archived.  For every (draw, case, side) cell it recomputes the CV exactly the
way ``scripts/run_gate.cv()`` does, validates that it reproduces the recorded
``metrics[case][side][*_cv]``, and then asks which *mechanism* produced the
number:

  * leave-one-out   -- is a single sample carrying the whole CV?
  * drift           -- do the samples ramp up or down across the 8 draws?
  * robust scales   -- MAD/median and a trimmed CV, both computed from the very
                       same samples, i.e. no extra measurement cost

The point is to price the rule's fix: a robust scale would clear most of the
false rejections, but 111224 (a zero-delta no-op that the bar alone let
through) was caught by a *marginal* CV exceedance, not by an outlier.  A fix
that clears both would also let that no-op in.

Usage:  python benchmarks/results/gates/124004/cv_forensics.py
"""

from __future__ import annotations

import importlib.util
import json
import math
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
GATES = ROOT / "benchmarks/results/gates"
LIMIT = 0.08
CASES = ("decode_b1", "decode_b8", "prefill_512")


def draw_sources() -> list[tuple[str, str]]:
    """(run_dir_relative_to_gates, label) in the same order as the null pools.

    Imported from the null-recalibration script on purpose: the ``run_id`` that
    script prints in ``cv_breach.per_draw`` is a ledger id, not the archive
    directory, and the two disagree for the frozen A/A draws.
    """
    spec = importlib.util.spec_from_file_location(
        "_null_recalibration", GATES / "112156/null_recalibration.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return [(rel, label) for rel, label, _clean in mod.SOURCES]


def cv(values: list[float]) -> float:
    mean = statistics.fmean(values)
    return statistics.pstdev(values) / mean if mean else float("nan")


def mad_cv(values: list[float]) -> float:
    """1.4826 * MAD / median: the same quantity with a 50% breakdown point."""
    med = statistics.median(values)
    mad = statistics.median([abs(v - med) for v in values])
    return 1.4826 * mad / med if med else float("nan")


def trimmed_cv(values: list[float], drop_high: bool = True) -> float:
    """CV of the best 7 of 8 (drop the single most extreme sample)."""
    if len(values) < 3:
        return float("nan")
    ordered = sorted(values)
    keep = ordered[:-1] if drop_high else ordered[1:]
    return cv(keep)


def leave_one_out(values: list[float]) -> dict:
    """The smallest CV obtainable by removing exactly one sample."""
    best = None
    for i, _ in enumerate(values):
        rest = values[:i] + values[i + 1:]
        c = cv(rest)
        if best is None or c < best["cv_without"]:
            best = {"dropped_index": i, "cv_without": c,
                    "dropped_value": values[i], "n": len(rest)}
    assert best is not None
    best["reduction"] = 1.0 - best["cv_without"] / cv(values)
    return best


def spearman_with_index(values: list[float]) -> float:
    n = len(values)
    ranks = [0.0] * n
    order = sorted(range(n), key=lambda i: values[i])
    for rank, i in enumerate(order):
        ranks[i] = rank + 1.0
    mi = (n + 1) / 2.0
    num = sum((i + 1 - mi) * (ranks[i] - mi) for i in range(n))
    den = math.sqrt(sum((i + 1 - mi) ** 2 for i in range(n)) * sum((r - mi) ** 2 for r in ranks))
    return num / den if den else 0.0


def cells_for(draw_dir: Path) -> dict:
    """Recompute every cell's CV from the archived raw samples."""
    raw = json.loads((draw_dir / "raw.json").read_text())
    recorded = json.loads((draw_dir / "comparison.json").read_text())["metrics"]
    cells = {}
    for case in CASES:
        for side in ("baseline", "candidate"):
            reps = raw[side][case]
            dec = [r["decode_tok_s"] for r in reps if r.get("decode_tok_s")]
            out = [r["out_tok_s"] for r in reps if r.get("out_tok_s")]
            ttft = [r["ttft_p50_ms"] for r in reps if r.get("ttft_p50_ms")]
            primary = dec or out
            for metric, values, key in (
                ("primary_tok_s", primary, "primary_tok_s_cv"),
                ("ttft", ttft, "ttft_cv"),
            ):
                if len(values) < 2:
                    continue
                rec = recorded[case][side].get(key)
                cells[f"{case}.{side}.{metric}"] = {
                    "values": values,
                    "cv": cv(values),
                    "recorded_cv": rec,
                    "reproduces": rec is not None and abs(cv(values) - rec) < 1e-12,
                    "mad_cv": mad_cv(values),
                    # tk throughput: higher is better, so the low tail is the
                    # accident; latency: the high tail is.  Keep the direction
                    # that a sampler would actually trim.
                    "trimmed_cv": trimmed_cv(values, drop_high=(metric != "primary_tok_s")),
                    "drift": spearman_with_index(values),
                }
    return cells


def main() -> dict:
    sources = draw_sources()
    per_draw = {}
    for rel, label in sources:
        d = GATES / rel
        if not (d / "raw.json").is_file():
            continue
        cells = cells_for(d)
        breaches = {k: v for k, v in cells.items() if v["cv"] > LIMIT}
        for name, c in breaches.items():
            c["leave_one_out"] = leave_one_out(c["values"])
        per_draw[label] = {
            "run_id": rel,
            "cells": len(cells),
            "all_reproduce": all(c["reproduces"] for c in cells.values()),
            "max_cv": max(c["cv"] for c in cells.values()),
            "breaches": breaches,
        }

    measured = [v for v in per_draw.values() if v["cells"]]
    breach_cells = [(label, name, c)
                    for label, v in per_draw.items()
                    for name, c in v["breaches"].items()]

    # --- how much of the excess is a single sample? -----------------------
    loo = [c["leave_one_out"] for _, _, c in breach_cells]
    clears_by_loo = sum(1 for _, _, c in breach_cells
                        if c["leave_one_out"]["cv_without"] <= LIMIT)
    clears_by_mad = sum(1 for _, _, c in breach_cells if c["mad_cv"] <= LIMIT)
    clears_by_trim = sum(1 for _, _, c in breach_cells if c["trimmed_cv"] <= LIMIT)

    # --- counterfactual: swap the scale, keep the limit and the samples ---
    counterfactual = {}
    for name, key in (("mad", "mad_cv"), ("trimmed", "trimmed_cv")):
        still = []
        for rel, label in sources:
            d = GATES / rel
            if not (d / "raw.json").is_file():
                continue
            cells = cells_for(d)
            bad = [k for k, c in cells.items() if c[key] > LIMIT]
            if bad:
                still.append({"draw": label, "cells": bad})
        counterfactual[name] = {
            "draws_still_breaching": len(still),
            "draws_measured": len(measured),
            "rate": len(still) / len(measured) if measured else None,
            "detail": still,
        }

    detail = []
    for label, name, c in breach_cells:
        detail.append({
            "draw": label,
            "cell": name,
            "cv": c["cv"],
            "mad_cv": c["mad_cv"],
            "trimmed_cv": c["trimmed_cv"],
            "cv_without_worst_sample": c["leave_one_out"]["cv_without"],
            "worst_sample_dropped": c["leave_one_out"]["dropped_value"],
            "drift_spearman": c["drift"],
            "values": c["values"],
        })

    return {
        "schema": 1,
        "limit": LIMIT,
        "note": ("Read-only recomputation from archived raw.json. No benchmark is run, "
                 "no threshold is changed; the counterfactuals are arithmetic on the "
                 "samples the gate already took."),
        "draws_measured": len(measured),
        "draws_with_breach": sum(1 for v in measured if v["breaches"]),
        "breach_rate": (sum(1 for v in measured if v["breaches"]) / len(measured)) if measured else None,
        "all_cvs_reproduce": all(v["all_reproduce"] for v in measured),
        "breach_cells": len(breach_cells),
        "cleared_by_dropping_one_sample": clears_by_loo,
        "cleared_by_mad": clears_by_mad,
        "cleared_by_trimmed": clears_by_trim,
        "loo_reduction_median": statistics.median([c["reduction"] for c in loo]) if loo else None,
        "drift_abs_median": statistics.median([abs(c["drift"]) for _, _, c in breach_cells]) if breach_cells else None,
        "counterfactual": counterfactual,
        "detail": detail,
        "per_draw": {k: {"run_id": v["run_id"], "cells": v["cells"],
                         "max_cv": v["max_cv"],
                         "breaches": sorted(v["breaches"])}
                     for k, v in per_draw.items()},
    }


if __name__ == "__main__":
    out = main()
    dest = Path(__file__).resolve().parent / "cv_forensics.json"
    dest.write_text(json.dumps(out, indent=1, sort_keys=True))
    print(json.dumps({k: v for k, v in out.items()
                      if k in ("draws_measured", "draws_with_breach", "breach_rate",
                               "all_cvs_reproduce", "breach_cells",
                               "cleared_by_dropping_one_sample", "cleared_by_mad",
                               "cleared_by_trimmed", "loo_reduction_median",
                               "drift_abs_median")}, indent=1))

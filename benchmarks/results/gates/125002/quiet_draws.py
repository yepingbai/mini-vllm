"""Do quiet draws actually have quieter per-cell CV?

The archive keeps two load numbers per gate: ``provenance.env_start`` (the box
before the gate's own servers spin up) and ``comparison.loadavg`` (``env_end``,
which includes the gate's own two 8-thread servers and is therefore not a
host-load measurement).  This script uses ``env_start`` -- the honest one -- and
asks whether the per-cell CV the gate rejects draws on tracks it.

Read-only.  Reuses the CV recomputation from
``benchmarks/results/gates/124004/cv_forensics.py`` so both cycles share one
estimator.

Usage: python benchmarks/results/gates/125002/quiet_draws.py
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
FORENSICS = GATES / "124004/cv_forensics.py"


def load_forensics():
    spec = importlib.util.spec_from_file_location("_cv_forensics", FORENSICS)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def pearson(xs: list[float], ys: list[float]) -> float:
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return num / den if den else 0.0


def spearman(xs: list[float], ys: list[float]) -> float:
    def rank(vals: list[float]) -> list[float]:
        order = sorted(range(len(vals)), key=lambda i: vals[i])
        out = [0.0] * len(vals)
        for r, i in enumerate(order):
            out[i] = r + 1.0
        return out
    return pearson(rank(xs), rank(ys))


def main() -> dict:
    fx = load_forensics()
    rows = []
    for rel, label in fx.draw_sources():
        d = GATES / rel
        cmp = json.loads((d / "comparison.json").read_text())
        prov = cmp.get("provenance") or {}
        env_start = prov.get("env_start") or []
        cells = fx.cells_for(d)
        max_cv = max(c["cv"] for c in cells.values())
        drift = statistics.median([abs(c["drift"]) for c in cells.values()])
        rows.append({
            "label": label,
            "run_id": rel,
            "env_start_1m": env_start[0] if env_start else None,
            "env_end_1m": (cmp.get("loadavg") or [None])[0],
            "perf_index": cmp["perf_index"],
            "rounds": (cmp.get("config") or {}).get("rounds"),
            "max_cv": max_cv,
            "breach": max_cv > LIMIT,
            "median_abs_drift": drift,
            "worst_cell": max(cells.items(), key=lambda kv: kv[1]["cv"])[0],
        })

    known = [r for r in rows if r["env_start_1m"] is not None]
    quiet = [r for r in known if r["env_start_1m"] < 2.0]
    busy = [r for r in known if r["env_start_1m"] >= 2.0]

    def rate(group: list[dict]) -> dict:
        return {
            "n": len(group),
            "breaches": sum(1 for r in group if r["breach"]),
            "rate": (sum(1 for r in group if r["breach"]) / len(group)) if group else None,
            "max_cv_median": statistics.median([r["max_cv"] for r in group]) if group else None,
            "draws": [r["label"] for r in group],
        }

    xs = [r["env_start_1m"] for r in known]
    return {
        "schema": 1,
        "note": ("env_start is the host load before the gate's servers start; comparison.loadavg is "
                 "env_end and includes the gate itself, so it is not used as a host measurement. "
                 "Read-only: reuses the CV recomputation from 124004/cv_forensics.py."),
        "limit": LIMIT,
        "draws": len(known),
        "quiet_threshold_env_start_1m": 2.0,
        "quiet": rate(quiet),
        "busy": rate(busy),
        "correlation_env_start_vs_max_cv": {
            "pearson": pearson(xs, [r["max_cv"] for r in known]),
            "spearman": spearman(xs, [r["max_cv"] for r in known]),
        },
        "correlation_env_start_vs_median_abs_drift": {
            "pearson": pearson(xs, [r["median_abs_drift"] for r in known]),
            "spearman": spearman(xs, [r["median_abs_drift"] for r in known]),
        },
        "correlation_env_start_vs_perf_index": {
            "pearson": pearson(xs, [r["perf_index"] for r in known]),
            "spearman": spearman(xs, [r["perf_index"] for r in known]),
        },
        "per_draw": rows,
    }


if __name__ == "__main__":
    out = main()
    dest = Path(__file__).resolve().parent / "quiet_draws.json"
    dest.write_text(json.dumps(out, indent=1, sort_keys=True))
    print(json.dumps({k: v for k, v in out.items() if k.startswith(("quiet", "busy", "correlation", "draws"))}, indent=1))

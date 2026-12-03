"""Replay the shipped judge over every archived gate draw, then over variants.

V0 uses each file's recorded ``config`` verbatim, so its verdict must equal the
recorded ``failure_reasons``; that is the validator for everything else.
V1-V3 switch individual rule families off by argument (never by editing the
judge), so the comparison stays honest about what a variant would accept.

Also measures whether CV carries information about ``perf_index`` -- if it does
not, demoting CV from veto to record costs nothing on this archive.
"""

import argparse
import glob
import json
import math
import pathlib
import statistics
import sys

sys.path.insert(0, "scripts")
import run_gate as G


def ns(cfg, **over):
    a = argparse.Namespace(
        sentinel_max_cv=cfg.get("sentinel_max_cv", 0.2),
        max_cv=cfg.get("max_cv", 0.08),
        min_samples=cfg.get("min_samples", 2),
        sentinel_min_ratio=cfg.get("sentinel_min_ratio", 0.9),
        min_perf_index=cfg.get("min_perf_index", 1.03),
        no_consistency=False,
        rounds=cfg.get("rounds", 4),
    )
    for k, v in over.items():
        setattr(a, k, v)
    return a


def run(doc, cfg, floors, **over):
    G.CASE_FLOORS = floors
    return G.decide(doc["metrics"], doc.get("rounds") or [], ns(cfg, **over), set())


def max_cv(doc):
    vals = []
    for item in doc["metrics"].values():
        for side in ("baseline", "candidate"):
            for k in ("primary_tok_s_cv", "ttft_cv"):
                v = item[side].get(k)
                if v is not None:
                    vals.append(v)
    return max(vals) if vals else float("nan")


def pearson(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if not sx or not sy:
        return float("nan")
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)


def main():
    saved = dict(G.CASE_FLOORS)
    paths = sorted(glob.glob("benchmarks/results/gates/*/comparison.json"))
    docs = [(p, json.load(open(p))) for p in paths]

    rows = []
    for p, doc in docs:
        cfg = doc.get("config") or {}
        rid = doc.get("run_id") or pathlib.Path(p).parent.name
        rec = sorted(doc.get("failure_reasons") or [])
        pi = doc.get("perf_index")
        v0_pi, v0 = run(doc, cfg, saved)
        rows.append({
            "run_id": rid,
            "perf_index": pi,
            "recorded_passed": doc.get("passed"),
            "recorded_reasons": rec,
            "v0_reasons": sorted(v0),
            "v0_matches": (sorted(v0) == rec)
            and (v0_pi is not None and pi is not None and abs(v0_pi - pi) < 1e-9),
            "max_cv": max_cv(doc),
        })

    variants = {
        "V0_shipped": {},
        "V1_cv_recorded": {"max_cv": 1e9},
        "V2_cv_and_floors_off": {"max_cv": 1e9, "_zero_floors": True},
        "V3_bar_only": {"max_cv": 1e9, "_zero_floors": True, "no_consistency": True},
    }
    summary = {}
    for name, spec in variants.items():
        spec = dict(spec)
        floors = ({k: 0.0 for k in saved} if spec.pop("_zero_floors", False) else saved)
        acc = []
        for p, doc in docs:
            cfg = doc.get("config") or {}
            _, reasons = run(doc, cfg, floors, **spec)
            if not reasons:
                acc.append(doc.get("run_id") or pathlib.Path(p).parent.name)
        summary[name] = {"accepted": len(acc), "accepted_ids": acc, "of_draws": len(docs)}

    paired = [r for r in rows if r["perf_index"] is not None]
    clear = [r for r in paired if r["perf_index"] >= 1.03]
    below = [r for r in paired if r["perf_index"] < 1.03]

    def stat(rs, key, fn):
        return fn([r[key] for r in rs]) if rs else None

    out = {
        "draws": len(rows),
        "v0_reproduction": {
            "exact_match": sum(1 for r in rows if r["v0_matches"]),
            "mismatched": [r["run_id"] for r in rows if not r["v0_matches"]],
            "note": "V0 用记录里的 config 调 decide()，应与 comparison.json 的 failure_reasons 完全一致；"
                    "不一致说明该文件 config 没记全判据参数，V1+ 的差值要打折。",
        },
        "variants": summary,
        "cv_information": {
            "corr_perf_index_vs_max_cv": pearson([r["perf_index"] for r in paired],
                                                 [r["max_cv"] for r in paired]),
            "bar_clearers": len(clear),
            "bar_clearers_mean_max_cv": stat(clear, "max_cv", statistics.mean),
            "bar_clearers_median_max_cv": stat(clear, "max_cv", statistics.median),
            "below_bar_mean_max_cv": stat(below, "max_cv", statistics.mean),
            "below_bar_median_max_cv": stat(below, "max_cv", statistics.median),
            "note": "CV 若与 perf_index 正相关、或过 bar 者 CV 系统性更高，则 CV 否决在防"
                    "『噪声撑出来的高 pi』；相关系数≈0 则它只在否决随机抽样。",
        },
        "rows": rows,
    }
    pathlib.Path("benchmarks/results/gates/105002/judge_replay.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps({k: out[k] for k in ("draws", "v0_reproduction", "variants", "cv_information")},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

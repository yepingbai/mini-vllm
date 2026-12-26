"""Does more rounds help?  Replay the REAL acceptance function on archived samples.

docs/PROPOSAL_GATE_CALIBRATION.md compared options A/E/H with a model of the
median-of-R estimator only.  That model ignored two rules that are also in the
verdict and that more rounds interact with:

  * the CV ceiling (``--max-cv``): ``primary_tok_s_cv`` and ``ttft_cv`` are
    computed on every sample of an arm POOLED ACROSS ALL ROUNDS
    (run_gate.py: ``collect(raw[tag][case])`` at the end), so --rounds 8 puts 16
    samples in the CV instead of 8;
  * the consistency rule: ``median(per-round perf_index) > 1.0``, also over R
    values.

This script block-resamples the 58 archived gate runs that still carry both
comparison.json and raw.json (all --reps 1 --rounds 4 => 4 round-blocks of 2
samples per arm per case) to estimate, for R in {4,8,16}:

  P(cv_breach)          -- instrument validity, essentially candidate-independent
  P(bar_fail)           -- median perf_index < 1.03
  P(consistency_fail)   -- median of per-round perf_index <= 1.0
  P(pass)               -- all of the above clear

on two populations: the runs as measured (real candidates, effect unknown) and a
synthetic A/A null (each side draws its own round-blocks from the same arm) to
read the false-pass rate at the 1.03 bar and at E's 1.02 bar.

Caveats printed with the results: resampling with replacement from 4 observed
rounds cannot invent new round states, so the R=8/16 columns assume the 4
observed states are the whole population (they understate between-round spread
if load regimes differ) -- they measure how the RULES scale with R, not the true
error of a future run.

Read-only.  Writes only its own JSON next to itself.
"""

import glob
import json
import os
import random
import statistics as st

ROOT = "/data/home/lucasbai/code/mini-vllm"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "gate_rule_scaling.json")
CV_LIMIT = 0.08
CASES = ("decode_b1", "decode_b8", "prefill_512")
N_DRAW = 200
SEED = 20261203


def cv(vals):
    if len(vals) < 2:
        return None
    m = st.mean(vals)
    if m <= 0:
        return None
    return st.pstdev(vals) / m


def collect(samples):
    out = [s["out_tok_s"] for s in samples if s.get("out_tok_s")]
    dec = [s["decode_tok_s"] for s in samples if s.get("decode_tok_s")]
    ttft = [s["ttft_p50_ms"] for s in samples if s.get("ttft_p50_ms")]
    primary = dec or out
    return {"primary": primary, "ttft": ttft,
            "p50": st.median(primary) if primary else None,
            "ttft50": st.median(ttft) if ttft else None}


def ratio(a, b):
    if not a or not b or a <= 0 or b <= 0:
        return None
    return a / b


def case_ratio(case, base, cand):
    if case == "prefill_512":
        return ratio(base["ttft50"], cand["ttft50"])
    return ratio(cand["p50"], base["p50"])


def load_runs():
    runs = []
    for p in sorted(glob.glob(os.path.join(ROOT, "benchmarks/results/gates/*/comparison.json"))):
        d = json.load(open(p))
        rp = os.path.join(os.path.dirname(p), "raw.json")
        if not os.path.exists(rp):
            continue
        cfg = d.get("config") or {}
        if cfg.get("reps") != 1 or cfg.get("rounds") != 4:
            continue
        raw = json.load(open(rp))
        blocks = {}
        ok = True
        for tag in ("baseline", "candidate"):
            for case in CASES:
                samples = raw[tag][case]
                if len(samples) != 8:
                    ok = False
                    break
                blocks[(tag, case)] = [samples[0:2], samples[2:4], samples[4:6], samples[6:8]]
        if not ok:
            continue
        runs.append({
            "run_id": d.get("run_id"),
            "perf_index": d.get("perf_index"),
            "passed": d.get("passed"),
            "aa": "aa" in str(d.get("run_id", "")) or "repro" in str(d.get("run_id", "")),
            "blocks": blocks,
            "loadavg_end": d.get("loadavg"),
        })
    return runs


def judge(base_blocks, cand_blocks, R, bar):
    """Replay decide() on one resampled draw.  base_blocks/cand_blocks: lists of
    R (2-sample) blocks per case."""
    cv_bad, per_round = [], []
    for case in CASES:
        bb = [s for r in range(R) for blk in base_blocks[(r, case)] for s in blk]
        cb = [s for r in range(R) for blk in cand_blocks[(r, case)] for s in blk]
        for side, blks in (("baseline", bb), ("candidate", cb)):
            agg = collect(blks)
            for key, vals in (("primary_tok_s_cv", agg["primary"]), ("ttft_cv", agg["ttft"])):
                v = cv(vals)
                if v is not None and v > CV_LIMIT:
                    cv_bad.append(f"{case}.{side}.{key}")
    for r in range(R):
        triad = [case_ratio(case,
                            collect([s for blk in base_blocks[(r, case)] for s in blk]),
                            collect([s for blk in cand_blocks[(r, case)] for s in blk]))
                 for case in CASES]
        per_round.append(None if any(v is None for v in triad) else
                         (triad[0] * triad[1] * triad[2]) ** (1 / 3))
    vals = [v for v in per_round if v is not None]
    pi = st.median([v if v is not None else 1.0 for v in per_round]) if per_round else None
    bar_fail = (pi is None) or pi < bar
    cons_fail = len(vals) < R or st.median(vals) <= 1.0
    return {"pi": pi, "cv_bad": cv_bad, "bar_fail": bar_fail, "cons_fail": cons_fail,
            "pass": (not bar_fail) and (not cv_bad) and (not cons_fail)}


def simulate(runs, R, bar, null, rng, n_draw=N_DRAW):
    cv_hits = bar_fail = cons_fail = passed = 0
    pis = []
    for run in runs:
        for _ in range(n_draw):
            pick = [rng.randrange(4) for _ in range(R)]
            base = {(i, case): [run["blocks"][("baseline", case)][pick[i]]] for i in range(R) for case in CASES}
            if null:
                pick2 = [rng.randrange(4) for _ in range(R)]
                cand = {(i, case): [run["blocks"][("baseline", case)][pick2[i]]] for i in range(R) for case in CASES}
            else:
                cand = {(i, case): [run["blocks"][("candidate", case)][pick[i]]] for i in range(R) for case in CASES}
            v = judge(base, cand, R, bar)
            cv_hits += bool(v["cv_bad"])
            bar_fail += v["bar_fail"]
            cons_fail += v["cons_fail"]
            passed += v["pass"]
            if v["pi"] is not None:
                pis.append(v["pi"])
    n = len(runs) * n_draw
    return {
        "R": R, "bar": bar, "n": n,
        "p_cv_breach": round(cv_hits / n, 4),
        "p_bar_fail": round(bar_fail / n, 4),
        "p_consistency_fail": round(cons_fail / n, 4),
        "p_pass": round(passed / n, 4),
        "pi_mean": round(st.mean(pis), 5),
        "pi_sd": round(st.pstdev(pis), 5),
        "pi_p05": round(sorted(pis)[int(0.05 * len(pis))], 4),
        "pi_p95": round(sorted(pis)[int(0.95 * len(pis))], 4),
    }


def main():
    runs = load_runs()
    rng = random.Random(SEED)
    aa = [r for r in runs if r["aa"]]
    real = [r for r in runs if not r["aa"]]
    out = {
        "n_runs": len(runs), "n_aa": len(aa), "n_real": len(real),
        "runs": [{"run_id": r["run_id"], "perf_index": r["perf_index"], "passed": r["passed"],
                  "loadavg_end": r["loadavg_end"], "aa": r["aa"]} for r in runs],
        "real_candidates": {}, "aa_null": {},
    }
    print(f"runs={len(runs)} (aa={len(aa)}, real={len(real)}), draws per run per cell={N_DRAW}\n")
    print("== real candidates as measured (effect unknown, mixes instrument + effect) ==")
    print(f"{'R':>3} {'bar':>5} {'P(cv)':>7} {'P(bar)':>7} {'P(cons)':>8} {'P(pass)':>8} {'pi_sd':>7} {'p05':>7} {'p95':>7}")
    for R in (4, 8, 16):
        cell = simulate(real, R, 1.03, False, rng)
        out["real_candidates"][f"R{R}_bar1.03"] = cell
        print(f"{R:>3} {1.03:>5} {cell['p_cv_breach']:>7} {cell['p_bar_fail']:>7} "
              f"{cell['p_consistency_fail']:>8} {cell['p_pass']:>8} {cell['pi_sd']:>7} "
              f"{cell['pi_p05']:>7} {cell['pi_p95']:>7}")

    print("\n== synthetic A/A null (both sides drawn from the baseline arm) ==")
    print(f"{'R':>3} {'bar':>5} {'P(cv)':>7} {'P(bar)':>7} {'P(cons)':>8} {'P(pass)':>8} {'pi_sd':>7} {'p05':>7} {'p95':>7}")
    for bar in (1.03, 1.02):
        for R in (4, 8, 16):
            cell = simulate(real, R, bar, True, rng, n_draw=120)
            out["aa_null"][f"R{R}_bar{bar}"] = cell
            print(f"{R:>3} {bar:>5} {cell['p_cv_breach']:>7} {cell['p_bar_fail']:>7} "
                  f"{cell['p_consistency_fail']:>8} {cell['p_pass']:>8} {cell['pi_sd']:>7} "
                  f"{cell['pi_p05']:>7} {cell['pi_p95']:>7}")
        print()

    out["notes"] = [
        "resampling with replacement from the 4 observed round-blocks: R=8/16 columns scale the RULES with R, "
        "they do not add new round states, so between-round spread from unobserved load regimes is understated",
        "the A/A null draws the two sides' round-blocks independently, an upper bound on null dispersion "
        "(real arms share the round's host state within a round)",
        "CV ceiling uses --max-cv 0.08 on primary_tok_s_cv and ttft_cv of every case and side, exactly as decide()",
        "consistency rule is median(per-round perf_index) > 1.0, as decide()",
    ]
    with open(OUT, "w") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    print("wrote", OUT)


if __name__ == "__main__":
    main()

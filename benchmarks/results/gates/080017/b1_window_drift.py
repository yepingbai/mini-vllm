"""Is b1's round-level drift a slow *within-process* wandering, or does it need the
two-arm pass structure to appear?

073009/074047 pinned the variance to the round cell: sample-within sd is 1.08% (b1),
while the round level moves 4.59%.  Two arms sampled 2x each inside one round see
different slices of that movement, which is why rho(b1) = -0.14 (no cancellation).
This probe removes the arms entirely: one process, one engine, the three gate cases
measured back-to-back for ~10 cycles, timestamps kept.  If a single process wanders
by ~4-5% over tens of seconds, the drift is machine state and only more rounds (or
more time per round) average it; if it stays near the 1% sample scatter, the drift
must come from something the arms introduce (process creation, placement, cache
eviction), which is a harness knob.
"""
import json, os, sys, time, statistics
os.environ["OMP_NUM_THREADS"] = "8"; os.environ["MKL_NUM_THREADS"] = "8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
sys.argv = [sys.argv[0], "--out", "/tmp/bench_gate_probe_080017", "--model", "/data/home/lucasbai/models/Qwen3-0.6B"]  # bench_gate parses argv at import
from benchmarks.bench_gate import run_case  # noqa: E402
from mini_vllm import LLMEngine

g = json.load(open("benchmarks/golden/golden.json"))
pc = g["perf_cases"]
prompts = {
    "decode_b1": [list(pc["decode_b1"]["prompt_token_ids"])],
    "decode_b8": [list(p) for p in pc["decode_b8"]["prompt_token_ids"]],
    "prefill_512": [list(pc["prefill_512"]["prompt_token_ids"])],
}
max_tokens = {"decode_b1": 16, "decode_b8": 16, "prefill_512": 1}

def loadavg():
    return float(open("/proc/loadavg").read().split()[0])

def mhz():
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("cpu MHz"):
                return round(float(line.split(":")[1]), 1)
    except Exception:
        pass
    return None

eng = LLMEngine("/data/home/lucasbai/models/Qwen3-0.6B", trace=lambda r: None, device="cpu", dtype="float32",
                max_model_len=2048, max_num_seqs=16, max_num_batched_tokens=2048, kvcache_block_size=32,
                num_kvcache_blocks=256, enforce_eager=True, enable_prefix_caching=False)
# warm up every case once so the first sampled cycle is not a page-fault artefact
for c in ("decode_b1", "decode_b8", "prefill_512"):
    run_case(eng, prompts[c], max_tokens[c])

CYCLES = 10
rows, t0 = [], time.perf_counter()
for i in range(CYCLES):
    for c in ("decode_b1", "decode_b8", "prefill_512"):
        la, f = loadavg(), mhz()
        r = run_case(eng, prompts[c], max_tokens[c])
        rows.append({"cycle": i, "case": c, "t_s": round(time.perf_counter() - t0, 3),
                     "wall_s": round(r["wall_s"], 4), "decode_tok_s": r["decode_tok_s"],
                     "out_tok_s": round(r["out_tok_s"], 3), "ttft_p50_ms": r["ttft_p50_ms"],
                     "loadavg1": la, "cpu_mhz": f})

def mean(v):
    return statistics.fmean(v)


def sd_pct(v):
    m = mean(v)
    return 100.0 * statistics.pstdev(v) / m if len(v) > 1 else 0.0


def dev(v):
    m = mean(v)
    return [100.0 * (x - m) / m for x in v]


def ac(d, lag):
    n = len(d)
    if n <= lag + 1:
        return None
    mu = mean(d)
    num = sum((d[i] - mu) * (d[i + lag] - mu) for i in range(n - lag))
    den = sum((x - mu) ** 2 for x in d)
    return num / den if den else None


def corr(a, b):
    if len(a) < 3:
        return None
    mu, mv = mean(a), mean(b)
    num = sum((x - mu) * (y - mv) for x, y in zip(a, b))
    da = sum((x - mu) ** 2 for x in a) ** 0.5
    db = sum((y - mv) ** 2 for y in b) ** 0.5
    return num / (da * db) if da and db else None


metric = {"decode_b1": "decode_tok_s", "decode_b8": "decode_tok_s", "prefill_512": "out_tok_s"}
res = {"cycles": CYCLES, "rows": rows, "per_case": {}, "cross_case": {}}
series = {}
for c in ("decode_b1", "decode_b8", "prefill_512"):
    vals = [r[metric[c]] for r in rows if r["case"] == c]
    series[c] = dev(vals)
    pairs = [mean(vals[i:i + 2]) for i in range(0, len(vals) - 1, 2)]
    res["per_case"][c] = {
        "metric": metric[c],
        "values": [round(v, 4) for v in vals],
        "mean": round(mean(vals), 4),
        "sample_sd_pct": round(sd_pct(vals), 2),
        "pairs_of_2": [round(p, 4) for p in pairs],
        "pair_sd_pct": round(sd_pct(pairs), 2),
        "lag1_autocorr": None if ac(series[c], 1) is None else round(ac(series[c], 1), 3),
        "lag2_autocorr": None if ac(series[c], 2) is None else round(ac(series[c], 2), 3),
        "lag3_autocorr": None if ac(series[c], 3) is None else round(ac(series[c], 3), 3),
        "range_pct": round(max(series[c]) - min(series[c]), 2),
    }
for a, b in (("decode_b1", "decode_b8"), ("decode_b1", "prefill_512"), ("decode_b8", "prefill_512")):
    res["cross_case"][f"{a}~{b}"] = None if corr(series[a], series[b]) is None else round(corr(series[a], series[b]), 3)
res["host"] = {"loadavg1_min": min(r["loadavg1"] for r in rows), "loadavg1_max": max(r["loadavg1"] for r in rows),
               "cpu_mhz_values": sorted({r["cpu_mhz"] for r in rows})}
res["cycle_wall_s"] = round(time.perf_counter() - t0, 1)
json.dump(res, open("benchmarks/results/gates/080017/b1_window_drift.json", "w"), indent=2)
pc = res["per_case"]
print("cycle_wall_s", res["cycle_wall_s"])
for c in pc:
    v = pc[c]
    print(f"{c:12s} mean={v['mean']:9.3f} sample_sd={v['sample_sd_pct']:5.2f}% "
          f"pair_sd={v['pair_sd_pct']:5.2f}% range={v['range_pct']:5.2f}% "
          f"ac1={v['lag1_autocorr']} ac2={v['lag2_autocorr']} ac3={v['lag3_autocorr']}")
print("cross_case", res["cross_case"])
print("host", res["host"])

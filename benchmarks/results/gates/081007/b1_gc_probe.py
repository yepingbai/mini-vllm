"""Is b1's 6% single-process wander (080017: lag-1 0.669, correlation time ~11 s) caused by
Python garbage collection?  The engine allocates fresh tensors every decode step, CPython's
generational GC fires on allocation-count thresholds, and one collect() walks the whole live
heap -- which at ~11 s period and ~56 ms/step would look exactly like a slow wander.  This
probe timestamps every gc collection (gc.callbacks) while running the three gate cases, then
repeats the same 6-cycle block with gc disabled, then again with gc back on (A-B-A), so the
drift can be attributed to collections rather than to time.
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

import gc
gc_events = []
def _cb(phase, info):
    if phase == "start":
        gc_events.append({"t_s": round(time.perf_counter() - t0, 4), "gen": info["generation"]})
gc.callbacks.append(_cb)

BLOCK = 6
PHASES = ["on", "off", "on"]   # A-B-A so a slow host drift cannot masquerade as a GC effect
rows, t0 = [], time.perf_counter()
for pi, phase in enumerate(PHASES):
    if phase == "off":
        gc.disable()
    else:
        gc.enable()
    for i in range(BLOCK):
        for c in ("decode_b1", "decode_b8", "prefill_512"):
            la, f = loadavg(), mhz()
            n_events = len(gc_events)
            r = run_case(eng, prompts[c], max_tokens[c])
            rows.append({"block": pi, "phase": phase, "cycle": i, "case": c,
                         "t_s": round(time.perf_counter() - t0, 3),
                         "wall_s": round(r["wall_s"], 4), "decode_tok_s": r["decode_tok_s"],
                         "out_tok_s": round(r["out_tok_s"], 3), "ttft_p50_ms": r["ttft_p50_ms"],
                         "gc_events_in_window": len(gc_events) - n_events,
                         "loadavg1": la, "cpu_mhz": f})
gc.enable()

def mean(v):
    return statistics.fmean(v)


def sd_pct(v):
    return 100.0 * statistics.pstdev(v) / mean(v) if len(v) > 1 else 0.0


def ac(d, lag):
    n = len(d)
    if n <= lag + 1:
        return None
    mu = mean(d)
    num = sum((d[i] - mu) * (d[i + lag] - mu) for i in range(n - lag))
    den = sum((x - mu) ** 2 for x in d)
    return num / den if den else None


def dev(v):
    m = mean(v)
    return [100.0 * (x - m) / m for x in v]


def corr(a, b):
    mu, mv = mean(a), mean(b)
    num = sum((x - mu) * (y - mv) for x, y in zip(a, b))
    da = sum((x - mu) ** 2 for x in a) ** 0.5
    db = sum((y - mv) ** 2 for y in b) ** 0.5
    return num / (da * db) if da and db else None


metric = {"decode_b1": "decode_tok_s", "decode_b8": "decode_tok_s", "prefill_512": "out_tok_s"}
res = {"blocks": BLOCK, "phases": PHASES, "rows": rows,
       "gc_total_events": len(gc_events),
       "gc_events_by_gen": {str(gen): sum(1 for e in gc_events if e["gen"] == gen) for gen in range(3)},
       "gc_events_by_phase": {}, "per_case": {}}
for pi, phase in enumerate(PHASES):
    evs = [e for e in gc_events if True]
for pi, phase in enumerate(PHASES):
    seg = [r for r in rows if r["block"] == pi]
    tw0 = seg[0]["t_s"]; tw1 = seg[-1]["t_s"]
    res["gc_events_by_phase"][f"{pi}-{phase}"] = {
        "events_in_block": sum(1 for e in gc_events if tw0 <= e["t_s"] <= tw1),
        "block_t_s": [tw0, tw1],
    }
    for c in metric:
        vals = [r[metric[c]] for r in seg if r["case"] == c]
        gcw = [r["gc_events_in_window"] for r in seg if r["case"] == c]
        key = f"{c}|{pi}-{phase}"
        res["per_case"][key] = {
            "n": len(vals), "mean": round(mean(vals), 4),
            "sd_pct": round(sd_pct(vals), 2),
            "values": [round(v, 4) for v in vals],
            "gc_events_per_window_total": sum(gcw),
            "corr_toksvs_gc": None if len(set(gcw)) < 2 else round(corr(vals, [float(x) for x in gcw]), 3),
        }
# pooled comparison for b1: gc on (blocks 0 and 2) vs off (block 1)
def pool(case, phase):
    out = []
    for pi, ph in enumerate(PHASES):
        if ph == phase:
            out += [r[metric[case]] for r in rows if r["block"] == pi and r["case"] == case]
    return out
res["pooled"] = {}
for c in metric:
    on, off = pool(c, "on"), pool(c, "off")
    res["pooled"][c] = {"on_mean": round(mean(on), 4), "on_sd_pct": round(sd_pct(on), 2),
                        "on_n": len(on),
                        "off_mean": round(mean(off), 4), "off_sd_pct": round(sd_pct(off), 2),
                        "off_n": len(off),
                        "on_over_off": round(mean(on) / mean(off), 4),
                        "sd_on_over_off": round(sd_pct(on) / sd_pct(off), 3) if sd_pct(off) else None}
b1 = [r["decode_tok_s"] for r in rows if r["case"] == "decode_b1"]
res["b1_all"] = {"n": len(b1), "sd_pct": round(sd_pct(b1), 2),
                 "lag1": None if ac(dev(b1), 1) is None else round(ac(dev(b1), 1), 3)}
res["probe_wall_s"] = round(time.perf_counter() - t0, 1)
json.dump(res, open("benchmarks/results/gates/081007/b1_gc_probe.json", "w"), indent=2)
print("wall_s", res["probe_wall_s"], "gc events", len(gc_events), res["gc_events_by_gen"])
for k, v in res["per_case"].items():
    print(f"{k:26s} mean={v['mean']:9.3f} sd={v['sd_pct']:5.2f}% gc/window={v['gc_events_per_window_total']:3d} corr={v['corr_toksvs_gc']}")
print("pooled:")
for k, v in res["pooled"].items():
    print(f"  {k:12s} on {v['on_mean']:8.3f} (sd {v['on_sd_pct']:4.2f}%, n={v['on_n']}) | off {v['off_mean']:8.3f} "
          f"(sd {v['off_sd_pct']:4.2f}%, n={v['off_n']}) | on/off {v['on_over_off']} sd_ratio {v['sd_on_over_off']}")
print("b1_all", res["b1_all"])

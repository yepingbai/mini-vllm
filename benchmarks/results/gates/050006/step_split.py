"""Apportion engine.step() for decode_b1 into runner.run (forward) and the rest.

Same engine config as benchmarks/bench_gate.py:build_engine, same golden prompt
ids.  Timing is attached by wrapping the runner, so nothing in mini_vllm changes.
"""
import json, os, sys, time
os.environ["OMP_NUM_THREADS"] = "8"; os.environ["MKL_NUM_THREADS"] = "8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
from mini_vllm import LLMEngine, SamplingParams

MODEL = "/data/home/lucasbai/models/Qwen3-0.6B"
g = json.load(open("benchmarks/golden/golden.json"))
tok = g["perf_cases"]["decode_b1"]["prompt_token_ids"]
eng = LLMEngine(MODEL, device="cpu", dtype="float32", max_model_len=2048, max_num_seqs=16,
                max_num_batched_tokens=2048, kvcache_block_size=32, num_kvcache_blocks=256,
                enforce_eager=True, enable_prefix_caching=True)
r = eng.model_runner
acc = {"run": [], "fwd": [], "step": []}
o_run, o_fwd = r.run, r.run_model
def run(*a, **k):
    t = time.perf_counter(); out = o_run(*a, **k)
    acc["run"].append((time.perf_counter() - t) * 1e3); return out
def fwd(*a, **k):
    t = time.perf_counter(); out = o_fwd(*a, **k)
    acc["fwd"].append((time.perf_counter() - t) * 1e3); return out
r.run, r.run_model = run, fwd

def drive(reps):
    for _ in range(reps):
        eng.add_request(list(tok), SamplingParams(temperature=0.0, max_tokens=16, ignore_eos=True))
        while not eng.is_finished():
            t = time.perf_counter(); eng.step()
            acc["step"].append((time.perf_counter() - t) * 1e3)

drive(1)                      # warm
for k in acc: acc[k].clear()
drive(3)
def med(v):
    v = sorted(v); return round(v[len(v) // 2], 1) if v else None
steps = acc["step"]
print(json.dumps({"n_steps": len(steps), "step_median_ms": med(steps),
                  "run_median_ms": med(acc["run"]), "fwd_median_ms": med(acc["fwd"]),
                  "overhead_median_ms": round(med(steps) - med(acc["run"]), 1) if acc["run"] else None,
                  "decode_tok_s": round((len(steps) - 1) * 1000 / sum(steps), 2),
                  "loadavg": open("/proc/loadavg").read().split()[:3]}))

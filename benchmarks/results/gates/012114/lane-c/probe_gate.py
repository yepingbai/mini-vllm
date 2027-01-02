"""Gate-geometry prefill_512 probe: ttft by width, op shares, GEMM ceiling.

Everything matches benchmarks/bench_gate.py's engine (block 32, 256 blocks,
max_model_len 2048, interop threads 1, prefix cache off, 8 decode threads).
Read-only: no repo file is touched.

Run: PYTHONDONTWRITEBYTECODE=1 python probe_gate.py --out gate.json
"""
import argparse
import json
import os
import statistics
import sys
import time

ap = argparse.ArgumentParser()
ap.add_argument("--repo", default="/data/home/lucasbai/code/mini-vllm")
ap.add_argument("--model", default="/data/home/lucasbai/models/Qwen3-0.6B")
ap.add_argument("--out", default="gate.json")
ap.add_argument("--reps", type=int, default=4)
ap.add_argument("--widths", default="8,16,20,24")
a = ap.parse_args()

DEC = 8
for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[k] = str(DEC)
sys.path.insert(0, a.repo)
import torch  # noqa: E402
import torch.nn.functional as F  # noqa: E402
from mini_vllm import LLMEngine, SamplingParams  # noqa: E402
from mini_vllm.engine.sequence import Sequence  # noqa: E402
from mini_vllm.utils.context import reset_context  # noqa: E402

torch.set_num_threads(DEC)
torch.set_num_interop_threads(1)

GOLDEN = json.load(open(os.path.join(a.repo, "benchmarks/golden/golden.json")))
PROMPT = GOLDEN["perf_cases"]["prefill_512"]["prompt_token_ids"]
assert len(PROMPT) == 512

rows = []
engine = LLMEngine(a.model, trace=lambda r: rows.append(r), device="cpu", dtype="float32",
                   max_model_len=2048, max_num_seqs=16, max_num_batched_tokens=2048,
                   kvcache_block_size=32, num_kvcache_blocks=256,
                   enforce_eager=True, enable_prefix_caching=False)
runner = engine.model_runner

SP = SamplingParams(temperature=0.0, max_tokens=1, ignore_eos=True)


def one(width):
    os.environ["MINI_VLLM_PREFILL_THREADS"] = str(width)
    rows.clear()
    t0 = time.perf_counter()
    engine.add_request(list(PROMPT), SP)
    engine.step()
    dt = (time.perf_counter() - t0) * 1e3
    while not engine.is_finished():
        engine.step()
    return dt, rows[0]


one(24)  # warm

widths = [int(x) for x in a.widths.split(",")]
samples = {w: [] for w in widths}
trace = {w: [] for w in widths}
order = []
for r in range(a.reps):
    seq_w = widths if r % 2 == 0 else list(reversed(widths))
    order.extend(seq_w)
    for w in seq_w:
        dt, row = one(w)
        samples[w].append(dt)
        trace[w].append(row)

res = {"prompt_len": len(PROMPT), "decode_threads": DEC, "order": order, "widths": {}}
for w in widths:
    s = samples[w]
    res["widths"][str(w)] = dict(ttft_ms=s, median_ms=statistics.median(s),
                                 min_ms=min(s),
                                 forward_ms=[r["forward_ms"] for r in trace[w]],
                                 step_ms=[r["step_ms"] for r in trace[w]])
    print(f"width {w:2d}: " + " ".join(f"{x:.1f}" for x in s) +
          f"  med {statistics.median(s):.1f}  min {min(s):.1f}"
          f"  fwd {statistics.median([r['forward_ms'] for r in trace[w]]):.1f}")

# ---------------- direct run_model, width forced ----------------
res["run_model"] = {}
seq = Sequence(list(PROMPT))
seq.num_scheduled_tokens = len(PROMPT)


def direct(w):
    os.environ["MINI_VLLM_PREFILL_THREADS"] = str(w)
    seq.num_cached_tokens = 0
    seq.num_scheduled_tokens = len(PROMPT)
    runner.plan_kv_mirror([seq], True)
    ids, pos = runner.prepare_prefill([seq])
    t0 = time.perf_counter()
    try:
        runner.run_model(ids, pos, True)
    finally:
        reset_context()
    return (time.perf_counter() - t0) * 1e3


for w in widths:
    direct(w)
    ts = [direct(w) for _ in range(3)]
    res["run_model"][str(w)] = dict(median_ms=statistics.median(ts), min_ms=min(ts), ms=ts)
    print(f"run_model width {w:2d}: " + " ".join(f"{x:.1f}" for x in ts) +
          f"  med {statistics.median(ts):.1f}")

# ---------------- profiler op shares at 24 ----------------
os.environ["MINI_VLLM_PREFILL_THREADS"] = "24"
one(24)
from torch.profiler import ProfilerActivity, profile  # noqa: E402

engine.add_request(list(PROMPT), SP)
with profile(activities=[ProfilerActivity.CPU]) as prof:
    engine.step()
while not engine.is_finished():
    engine.step()
ev = {}
for e in prof.key_averages():
    if e.self_cpu_time_total:
        ev[e.key] = dict(count=e.count, cpu_ms=e.self_cpu_time_total / 1e3)
res["profile_ops"] = ev
print("--- profiler (width 24) ---")
for ms, k, c in sorted(((v["cpu_ms"], k, v["count"]) for k, v in ev.items()), reverse=True)[:22]:
    print(f"  {ms:8.2f} ms  n={c:5d}  {k}")

# (sgemm ceiling lives in probe_ceil.py)
res["loadavg"] = open("/proc/loadavg").read().strip()

with open(a.out, "w") as f:
    json.dump(res, f, indent=1)
print("wrote", a.out)

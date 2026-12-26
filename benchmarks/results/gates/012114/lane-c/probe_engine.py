"""Read-only prefill_512 probe: in-situ ttft, step split and op shares.

No repo writes. Builds the gate model through the shipped engine and times the
single prefill step of a 512-token prompt with max_tokens=1, greedy, prefix
cache off -- the gate's third case.

Run: PYTHONDONTWRITEBYTECODE=1 python probe_engine.py --out engine.json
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
ap.add_argument("--out", default="engine.json")
ap.add_argument("--reps", type=int, default=5)
ap.add_argument("--widths", default="16,20,24")
ap.add_argument("--profile-width", type=int, default=24)
ap.add_argument("--profile", type=int, default=1)
a = ap.parse_args()

DECODE_THREADS = 8
os.environ["OMP_NUM_THREADS"] = str(DECODE_THREADS)
os.environ["MKL_NUM_THREADS"] = str(DECODE_THREADS)
os.environ["OPENBLAS_NUM_THREADS"] = str(DECODE_THREADS)
os.environ["NUMEXPR_NUM_THREADS"] = str(DECODE_THREADS)

sys.path.insert(0, a.repo)
import torch  # noqa: E402
from mini_vllm import LLMEngine, SamplingParams  # noqa: E402

GOLDEN = json.load(open(os.path.join(a.repo, "benchmarks/golden/golden.json")))
PROMPT = GOLDEN["perf_cases"]["prefill_512"]["prompt_token_ids"]
assert len(PROMPT) == 512, len(PROMPT)

trace_rows = []
engine = LLMEngine(
    a.model,
    trace=lambda row: trace_rows.append(row),
    max_model_len=1024,
    max_num_seqs=4,
    num_kvcache_blocks=4,
    enable_prefix_caching=False,
    device="cpu",
)


def one_prefill(width):
    os.environ["MINI_VLLM_PREFILL_THREADS"] = str(width)
    trace_rows.clear()
    sp = SamplingParams(temperature=0.0, max_tokens=1, ignore_eos=True)
    t0 = time.perf_counter()
    seq = engine.add_request(list(PROMPT), sp)
    outputs, _ = engine.step()
    dt = (time.perf_counter() - t0) * 1e3
    tok = outputs[0].token_id
    # drain the 1-token decode step so the next request starts clean
    while not engine.is_finished():
        engine.step()
    row = trace_rows[0] if trace_rows else {}
    return dt, row, tok


# warmup on both paths
one_prefill(16)
one_prefill(24)

widths = [int(x) for x in a.widths.split(",")]
samples = {w: [] for w in widths}
step_split = {w: [] for w in widths}
tokens = {}
order = []
for r in range(a.reps):
    seq_w = widths if r % 2 == 0 else list(reversed(widths))
    order.extend(seq_w)
    for w in seq_w:
        dt, row, tok = one_prefill(w)
        samples[w].append(dt)
        step_split[w].append(row)
        tokens.setdefault(w, set()).add(tok)

res = {"prompt_len": len(PROMPT), "decode_threads": DECODE_THREADS, "order": order,
       "widths": {}}
for w in widths:
    s = samples[w]
    rows = step_split[w]
    res["widths"][str(w)] = dict(
        ttft_ms=s, median_ms=statistics.median(s), min_ms=min(s),
        forward_ms=[r.get("forward_ms") for r in rows],
        schedule_ms=[r.get("schedule_ms") for r in rows],
        postprocess_ms=[r.get("postprocess_ms") for r in rows],
        step_ms=[r.get("step_ms") for r in rows],
        tokens=sorted(tokens[w]),
    )
    print(w, " ".join(f"{x:.1f}" for x in s), "med", f"{statistics.median(s):.1f}",
          "fwd", f"{statistics.median([r.get('forward_ms',0) for r in rows]):.1f}",
          "sched", f"{statistics.median([r.get('schedule_ms',0) for r in rows]):.2f}")

if a.profile:
    os.environ["MINI_VLLM_PREFILL_THREADS"] = str(a.profile_width)
    from torch.profiler import ProfilerActivity, profile

    # warm then profile exactly one prefill step
    one_prefill(a.profile_width)
    sp = SamplingParams(temperature=0.0, max_tokens=1, ignore_eos=True)
    engine.add_request(list(PROMPT), sp)
    with profile(activities=[ProfilerActivity.CPU], record_shapes=False) as prof:
        engine.step()
    while not engine.is_finished():
        engine.step()
    ev = {}
    for e in prof.key_averages():
        if e.self_device_time_total or e.self_cpu_time_total:
            ev[e.key] = dict(count=e.count, cpu_ms=e.self_cpu_time_total / 1e3,
                             total_ms=e.device_time_total / 1e3)
    res["profile_width"] = a.profile_width
    res["profile_ops"] = ev
    top = sorted(((v["cpu_ms"], k, v["count"]) for k, v in ev.items()), reverse=True)[:25]
    for ms, k, c in top:
        print(f"  {ms:8.2f} ms  n={c:5d}  {k}")

with open(a.out, "w") as f:
    json.dump(res, f, indent=1)
print("wrote", a.out)

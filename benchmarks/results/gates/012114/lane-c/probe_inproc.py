"""Which thread count is the engine's prefill mm actually using?

Builds the shipped engine, then prices the SAME shapes twice in one process:
 (a) standalone F.linear on freshly made tensors,
 (b) F.linear on the loaded model's real weights,
 (c) the real model forward through ModelRunner.run(seqs, is_prefill=True),
each at several torch.set_num_threads counts.  Read-only.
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
ap.add_argument("--out", default="inproc.json")
a = ap.parse_args()
os.environ["OMP_NUM_THREADS"] = "8"
os.environ["MKL_NUM_THREADS"] = "8"
os.environ["OPENBLAS_NUM_THREADS"] = "8"
os.environ["NUMEXPR_NUM_THREADS"] = "8"
sys.path.insert(0, a.repo)
import torch  # noqa: E402
import torch.nn.functional as F  # noqa: E402
from mini_vllm import LLMEngine, SamplingParams  # noqa: E402
from mini_vllm.engine.sequence import Sequence  # noqa: E402
from mini_vllm.utils.context import reset_context, set_context  # noqa: E402

GOLDEN = json.load(open(os.path.join(a.repo, "benchmarks/golden/golden.json")))
PROMPT = GOLDEN["perf_cases"]["prefill_512"]["prompt_token_ids"]

engine = LLMEngine(a.model, device="cpu", dtype="float32", max_model_len=2048,
                   max_num_seqs=16, max_num_batched_tokens=2048,
                   kvcache_block_size=32, num_kvcache_blocks=256,
                   enforce_eager=True, enable_prefix_caching=False)
runner = engine.model_runner
model = runner.model
torch.set_num_interop_threads(1)


def med(fn, n=3):
    fn(); fn()
    ts = []
    for _ in range(n):
        t = time.perf_counter(); fn(); ts.append((time.perf_counter() - t) * 1e3)
    return statistics.median(ts), min(ts)


# real per-shape pricing on the loaded weights
w_qkv = model.model.layers[0].self_attn.qkv_proj.weight
w_o = model.model.layers[0].self_attn.o_proj.weight
w_gu = model.model.layers[0].mlp.gate_up_proj.weight
w_down = model.model.layers[0].mlp.down_proj.weight
w_head = model.lm_head.weight
x = torch.randn(512, 1024)
xo = torch.randn(512, 2048)
xi = torch.randn(512, 3072)
x1 = torch.randn(1, 1024)

out = {"shapes": {}, "forward": {}}
for w in (8, 16, 20, 24):
    torch.set_num_threads(w)
    r = {}
    r["qkv"], _ = med(lambda: F.linear(x, w_qkv))
    r["o"], _ = med(lambda: F.linear(xo, w_o))
    r["gate_up"], _ = med(lambda: F.linear(x, w_gu))
    r["down"], _ = med(lambda: F.linear(xi, w_down))
    r["head1_plain"], _ = med(lambda: F.linear(x1, w_head))
    r["head1_panel"], _ = med(lambda: torch.bmm(
        x1.expand(4, -1, -1),
        w_head.view(4, w_head.size(0) // 4, w_head.size(1)).transpose(1, 2)))
    r["layer_ms"] = r["qkv"] + r["o"] + r["gate_up"] + r["down"]
    r["28layers_ms"] = r["layer_ms"] * 28
    out["shapes"][str(w)] = r
    print(f"w={w:2d} qkv {r['qkv']:.2f} o {r['o']:.2f} gu {r['gate_up']:.2f} dn {r['down']:.2f} "
          f"| 28L {r['28layers_ms']:.0f} ms | head plain {r['head1_plain']:.1f} panel {r['head1_panel']:.1f}")

# real forward through the runner (prefill path, mirror plan included)
seq = Sequence(list(PROMPT))
seq.num_scheduled_tokens = len(PROMPT)
for w in (8, 16, 20, 24):
    torch.set_num_threads(w)
    def run():
        seq.num_cached_tokens = 0
        seq.num_scheduled_tokens = len(PROMPT)
        runner.plan_kv_mirror([seq], True)
        ids, pos = runner.prepare_prefill([seq])
        torch.set_num_threads(w)
        try:
            logits = runner.run_model(ids, pos, True)
        finally:
            reset_context()
        return logits
    run()
    m, mn = med(run, 3)
    out["forward"][str(w)] = dict(median_ms=m, min_ms=mn)
    print(f"forward run_model w={w}: {m:.1f} ms (min {mn:.1f})")

out["get_num_threads_after"] = torch.get_num_threads()
with open(a.out, "w") as f:
    json.dump(out, f, indent=1)
print("threads now", torch.get_num_threads())
print("wrote", a.out)

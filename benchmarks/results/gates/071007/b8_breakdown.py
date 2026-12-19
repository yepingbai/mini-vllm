"""Where does a b8 decode step actually go, and why doesn't it thread-scale?

b8 is the only case with an unexplained shape: 84.57 tok/s => ~94.6 ms/step for 8 tokens,
the M=8 sgemm measured peak is 139.2 GFLOP/s (=> ~69 ms of math), weights stream 2.38 GB
in that step (=> 25 GB/s, far under the ~70 GB/s wall), and yet 16 threads measured 1.2%
*worse* than 8 (045010).  Either the linear part is a minority of the step, or the M=8 gemm
is latency-bound rather than throughput-bound.  This probe attributes the step in situ.
"""
import json, os, sys, time
os.environ["OMP_NUM_THREADS"] = "8"; os.environ["MKL_NUM_THREADS"] = "8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
import mini_vllm.layers.linear as LIN
import mini_vllm.layers.layernorm as LN
import mini_vllm.layers.rotary_embedding as RE
import mini_vllm.layers.attention as AT
import mini_vllm.layers.activation as AC
import mini_vllm.layers.embed_head as EH
import mini_vllm.layers.sampler as SM
import mini_vllm.engine.model_runner as MR
from mini_vllm import LLMEngine, SamplingParams

state = {"decode": False, "on": False}
acc = {}   # name -> [total_us, calls, flops, bytes]

def wrap(cls, name, is_linear=False):
    orig = cls.forward
    def fwd(self, *a, **kw):
        if not (state["on"] and state["decode"]):
            return orig(self, *a, **kw)
        t0 = time.perf_counter(); out = orig(self, *a, **kw); t1 = time.perf_counter()
        e = acc.setdefault(name, [0.0, 0, 0.0, 0.0])
        e[0] += (t1 - t0) * 1e6; e[1] += 1
        if is_linear:
            x = a[0] if a else kw.get("x")
            rows = int(x.shape[0]) if isinstance(x, torch.Tensor) else 1
            w = getattr(self, "weight", None)
            if w is not None and w.dim() == 2:
                e[2] += 2.0 * rows * w.shape[0] * w.shape[1]
                e[3] += w.numel() * w.element_size()
        return out
    cls.forward = fwd

for c in (LIN.QKVParallelLinear, LIN.RowParallelLinear, LIN.MergedColumnParallelLinear, LIN.ReplicatedLinear):
    wrap(c, c.__name__, is_linear=True)
wrap(LN.RMSNorm, "RMSNorm")
wrap(RE.RotaryEmbedding, "RotaryEmbedding")
wrap(AT.Attention, "Attention")
wrap(AC.SiluAndMul, "SiluAndMul")
wrap(EH.ParallelLMHead, "LMHead")
wrap(EH.VocabParallelEmbedding, "Embedding")
wrap(SM.Sampler, "Sampler")
run = MR.ModelRunner.run
def _run(self, seqs, is_prefill):
    state["decode"] = not is_prefill
    return run(self, seqs, is_prefill)
MR.ModelRunner.run = _run

g = json.load(open("benchmarks/golden/golden.json"))
prompts = [list(x) for x in g["perf_cases"]["decode_b8"]["prompt_token_ids"]]
rows = []
eng = LLMEngine("/data/home/lucasbai/models/Qwen3-0.6B", trace=rows.append, device="cpu", dtype="float32",
                max_model_len=2048, max_num_seqs=16, max_num_batched_tokens=2048, kvcache_block_size=32,
                num_kvcache_blocks=256, enforce_eager=True, enable_prefix_caching=False)
for pr in prompts:
    eng.add_request(pr, SamplingParams(temperature=0.0, max_tokens=16, ignore_eos=True))
steady = []
n = 0
while not eng.is_finished():
    acc.clear(); state["on"] = True
    out, nt = eng.step()
    state["on"] = False
    n += 1
    if n >= 4:   # skip warmup steps
        steady.append((dict((k, list(v)) for k, v in acc.items()), rows[-1]))
print("steps", len(steady), "seqs", rows[-1]["n_seqs"], "tokens/step", -rows[-1]["n_tokens"])
k = len(steady)
per = {}
for name in {kk for d, _ in steady for kk in d}:
    us = sum(d.get(name, [0, 0, 0, 0])[0] for d, _ in steady) / k
    calls = sum(d.get(name, [0, 0, 0, 0])[1] for d, _ in steady) / k
    fl = sum(d.get(name, [0, 0, 0, 0])[2] for d, _ in steady) / k
    by = sum(d.get(name, [0, 0, 0, 0])[3] for d, _ in steady) / k
    per[name] = {"ms_per_step": round(us / 1e3, 3), "calls_per_step": round(calls, 1),
                 "gflops": round(fl / (us * 1e-6) / 1e9, 1) if us else None,
                 "gb_per_s": round(by / (us * 1e-6) / 1e9, 1) if us else None,
                 "gflop_per_step": round(fl / 1e9, 3), "gb_per_step": round(by / 1e9, 3)}
fwd = sum(r["forward_ms"] for _, r in steady) / k
step = sum(r["step_ms"] for _, r in steady) / k
attributed = sum(v["ms_per_step"] for v in per.values())
tok = sum(-r["n_tokens"] for _, r in steady) / k / (step / 1e3)
res = {"cycle": "071007", "case": "decode_b8", "threads": 8, "model": "/data/home/lucasbai/models/Qwen3-0.6B",
       "method": "in-situ timing wrappers around every leaf layer class (no nesting); steady-state steps only",
       "step_ms": round(step, 3), "forward_ms": round(fwd, 3), "tok_per_s": round(tok, 2),
       "attributed_ms": round(attributed, 3), "unattributed_ms": round(fwd - attributed, 3),
       "per_class": dict(sorted(per.items(), key=lambda kv: -kv[1]["ms_per_step"])),
       "totals": {"gflop_per_step": round(sum(v["gflop_per_step"] for v in per.values()), 3),
                  "gb_per_step": round(sum(v["gb_per_step"] for v in per.values()), 3),
                  "overall_gflops": round(sum(v["gflop_per_step"] for v in per.values()) / (step / 1e3), 1),
                  "overall_gb_s": round(sum(v["gb_per_step"] for v in per.values()) / (step / 1e3), 2)}}
print(json.dumps(res, indent=1))
json.dump(res, open("benchmarks/results/gates/071007/b8_breakdown.json", "w"), indent=1)

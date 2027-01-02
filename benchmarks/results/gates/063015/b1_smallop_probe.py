"""In-situ b1 step cost of the small-op class (rmsnorm / rope) under variants.

Baseline first, then each candidate swapped in-process, same engine wiring as the
gate harness.  Prints per-variant b1 step ms + in-situ per-call costs.
"""
import json, os, sys, time
os.environ["OMP_NUM_THREADS"] = "8"; os.environ["MKL_NUM_THREADS"] = "8"
sys.path.insert(0, os.getcwd())
import torch
torch.set_num_threads(8); torch.set_num_interop_threads(1); torch.set_grad_enabled(False)
import torch.nn.functional as F
import mini_vllm.layers.linear as LL
import mini_vllm.layers.embed_head as EH
import mini_vllm.layers.attention as AT
import mini_vllm.layers.layernorm as LN
import mini_vllm.layers.rotary_embedding as RO
import mini_vllm.layers.activation as AC
import mini_vllm.engine.model_runner as MR
from mini_vllm import LLMEngine, SamplingParams

_orig_norm_fwd = LN.RMSNorm.forward
_orig_rope_fwd = RO.RotaryEmbedding.forward
_orig_apply = RO.apply_rotary_emb


def norm_fwd_fused(self, x, residual=None):
    if residual is None:
        return F.rms_norm(x, (x.shape[-1],), self.weight, self.eps)
    total = x + residual
    return F.rms_norm(total, (total.shape[-1],), self.weight, self.eps), total


def apply_rotary_no_cat(x, cos, sin):
    half = x.shape[-1] // 2
    out = torch.empty_like(x)
    o1 = out[..., :half]; o2 = out[..., half:]
    x1 = x[..., :half]; x2 = x[..., half:]
    torch.sub(x1 * cos, x2 * sin, out=o1)
    torch.add(x2 * cos, x1 * sin, out=o2)
    return out


def rope_fwd_no_cat(self, positions, query, key):
    cos_sin = self.cos_sin_cache[positions]
    cos, sin = cos_sin.chunk(2, dim=-1)
    return apply_rotary_no_cat(query, cos, sin), apply_rotary_no_cat(key, cos, sin)


state = {"decode": False}; agg = {}
def timer(name, fn):
    def w(*a, **k):
        t = time.perf_counter(); r = fn(*a, **k); dt = (time.perf_counter() - t) * 1e3
        if state["decode"]:
            e = agg.setdefault(name, [0.0, 0]); e[0] += dt; e[1] += 1
        return r
    return w

LL._linear = timer("linear_small", LL._linear)
EH._linear = timer("head", EH._linear)
LN.RMSNorm.forward = timer("rmsnorm", LN.RMSNorm.forward)
RO.RotaryEmbedding.forward = timer("rope", RO.RotaryEmbedding.forward)
_timed_norm_fwd = LN.RMSNorm.forward
_timed_rope_fwd = RO.RotaryEmbedding.forward
_timed_apply = RO.apply_rotary_emb
run = MR.ModelRunner.run
def _run(self, seqs, is_prefill):
    state["decode"] = not is_prefill
    return run(self, seqs, is_prefill)
MR.ModelRunner.run = _run

rows = []
g = json.load(open("benchmarks/golden/golden.json"))
tk = g["perf_cases"]["decode_b1"]["prompt_token_ids"]
eng = LLMEngine("/data/home/lucasbai/models/Qwen3-0.6B", trace=rows.append, device="cpu", dtype="float32",
                max_model_len=2048, max_num_seqs=16, max_num_batched_tokens=2048, kvcache_block_size=32,
                num_kvcache_blocks=256, enforce_eager=True, enable_prefix_caching=False)
sp = SamplingParams(temperature=0.0, max_tokens=16, ignore_eos=True)


def one_run(tag):
    global agg
    rows.clear(); agg.clear()
    eng.add_request(list(tk), sp)
    while not eng.is_finished(): eng.step()
    dec = [r for r in rows if not r["is_prefill"]]
    n = len(dec)
    step = sum(r["step_ms"] for r in dec) / n
    fwd = sum(r["forward_ms"] for r in dec) / n
    parts = {k: round(v[0] / n, 2) for k, v in agg.items()}
    return {"tag": tag, "steps": n, "b1_step_ms": round(step, 2), "forward_ms": round(fwd, 2),
            "parts_ms": parts, "per_call_us": {k: round(v[0] / v[1] * 1e3, 1) for k, v in agg.items()}}


res = []
res.append(one_run("baseline"))
LN.RMSNorm.forward = timer("rmsnorm", norm_fwd_fused)
res.append(one_run("rmsnorm_F.rms_norm"))
LN.RMSNorm.forward = _timed_norm_fwd
RO.apply_rotary_emb = apply_rotary_no_cat
RO.RotaryEmbedding.forward = timer("rope", rope_fwd_no_cat)
res.append(one_run("rope_no_cat"))
LN.RMSNorm.forward = timer("rmsnorm", norm_fwd_fused)
res.append(one_run("both"))
LN.RMSNorm.forward = _timed_norm_fwd
RO.RotaryEmbedding.forward = _timed_rope_fwd
RO.apply_rotary_emb = _timed_apply
res.append(one_run("baseline_recheck"))
json.dump(res, open("benchmarks/results/gates/063015/b1_smallop_probe.json", "w"), indent=1)
print(json.dumps(res, indent=1))

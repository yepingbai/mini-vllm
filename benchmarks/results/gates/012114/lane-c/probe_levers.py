"""In-situ interleaved A/B of every bit-exact prefill lever that survives.

Nothing in the repo is modified: variants are installed by monkeypatching the
module globals inside *this* process only, and each variant's logits are
compared bitwise against the shipped code.

Cases
  base : shipped mini_vllm
  L1   : RMSNorm  -> F.rms_norm  (fused norm kernel; bit-identical, see probe_ceil)
  L2   : L1 + contiguous-slot KV store via slice copy instead of index_copy_
  L3   : L2 + RoPE writes into the output buffer instead of torch.cat
"""
import json
import os
import statistics
import sys
import time

DEC = 8
for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[k] = str(DEC)
REPO = "/data/home/lucasbai/code/mini-vllm"
sys.path.insert(0, REPO)
import torch  # noqa: E402
import torch.nn.functional as F  # noqa: E402
from mini_vllm import LLMEngine, SamplingParams  # noqa: E402
from mini_vllm.engine.sequence import Sequence  # noqa: E402
from mini_vllm.layers import attention as attn_mod  # noqa: E402
from mini_vllm.layers import layernorm as ln_mod  # noqa: E402
from mini_vllm.layers import rotary_embedding as rope_mod  # noqa: E402
from mini_vllm.utils.context import reset_context  # noqa: E402

torch.set_num_threads(DEC)
torch.set_num_interop_threads(1)

GOLDEN = json.load(open(os.path.join(REPO, "benchmarks/golden/golden.json")))
PROMPT = GOLDEN["perf_cases"]["prefill_512"]["prompt_token_ids"]
engine = LLMEngine("/data/home/lucasbai/models/Qwen3-0.6B", device="cpu", dtype="float32",
                   max_model_len=2048, max_num_seqs=16, max_num_batched_tokens=2048,
                   kvcache_block_size=32, num_kvcache_blocks=256,
                   enforce_eager=True, enable_prefix_caching=False)
runner = engine.model_runner
SP = SamplingParams(temperature=0.0, max_tokens=1, ignore_eos=True)

ORIG = {"norm": ln_mod._norm, "store": attn_mod._store_kvcache_torch,
        "rope": rope_mod.apply_rotary_emb}
os.environ["MINI_VLLM_PREFILL_THREADS"] = "24"


def norm_fused(x, eps):
    return F.rms_norm(x, (x.shape[-1],), None, eps)


def store_slice(key, value, k_cache, v_cache, slot_mapping, slots_nonneg=None):
    flat_k = k_cache.view(-1, k_cache.size(-2), k_cache.size(-1))
    flat_v = v_cache.view(-1, v_cache.size(-2), v_cache.size(-1))
    if key.dtype == flat_k.dtype and slots_nonneg is not False:
        n = slot_mapping.numel()
        if n and (slot_mapping[1:] - slot_mapping[:-1] == 1).all():
            s = int(slot_mapping[0])
            if s >= 0:
                flat_k[s:s + n] = key
                flat_v[s:s + n] = value
                return
    return ORIG["store"](key, value, k_cache, v_cache, slot_mapping, slots_nonneg)


def rope_no_cat(x, cos, sin):
    out = torch.empty_like(x)
    o1, o2 = out.chunk(2, dim=-1)
    x1, x2 = x.chunk(2, dim=-1)
    torch.mul(x1, cos, out=o1)
    o1.sub_(x2 * sin)
    torch.mul(x2, cos, out=o2)
    o2.add_(x1 * sin)
    return out


def set_variant(v):
    ln_mod._norm = norm_fused if v in ("L1", "L2", "L3") else ORIG["norm"]
    attn_mod._store_kvcache_torch = store_slice if v in ("L2", "L3") else ORIG["store"]
    rope_mod.apply_rotary_emb = rope_no_cat if v == "L3" else ORIG["rope"]


seq = Sequence(list(PROMPT))


def logits(v):
    set_variant(v)
    seq.num_cached_tokens = 0
    seq.num_scheduled_tokens = list(PROMPT).__len__()
    runner.plan_kv_mirror([seq], True)
    ids, pos = runner.prepare_prefill([seq])
    try:
        return runner.run_model(ids, pos, True).clone()
    finally:
        reset_context()


def ttft(v):
    set_variant(v)
    engine.add_request(list(PROMPT), SP)
    t0 = time.perf_counter()
    engine.step()
    dt = (time.perf_counter() - t0) * 1e3
    while not engine.is_finished():
        engine.step()
    return dt


VARIANTS = ["base", "L1", "L2", "L3"]
ref = logits("base")
bits = {}
for v in VARIANTS:
    lg = logits(v)
    bits[v] = dict(bit_equal=bool(torch.equal(lg, ref)),
                   max_abs_diff=float((lg - ref).abs().max()))
    print(v, "bit_equal", bits[v]["bit_equal"], "max|d|", f"{bits[v]['max_abs_diff']:.3e}")

for v in VARIANTS:
    ttft(v)
    ttft(v)

samples = {v: [] for v in VARIANTS}
order = []
for r in range(4):
    seq_v = VARIANTS if r % 2 == 0 else list(reversed(VARIANTS))
    order.extend(seq_v)
    for v in seq_v:
        samples[v].append(ttft(v))
set_variant("base")

res = {"order": order, "bits": bits, "variants": {}}
base_med = statistics.median(samples["base"])
for v in VARIANTS:
    s = samples[v]
    med = statistics.median(s)
    res["variants"][v] = dict(ttft_ms=s, median_ms=med, min_ms=min(s),
                              ratio_vs_base=base_med / med,
                              saving_ms=base_med - med)
    print(f"{v:5s} " + " ".join(f"{x:7.1f}" for x in s) +
          f"  med {med:7.1f}  ratio_vs_base {base_med / med:.4f}"
          f"  saving {base_med - med:6.1f} ms")
res["base_median_ms"] = base_med
res["loadavg"] = open("/proc/loadavg").read().strip()
json.dump(res, open("/data/home/lucasbai/dsh_output/012114/lane-c/levers.json", "w"), indent=1)
print("wrote levers.json", res["loadavg"])

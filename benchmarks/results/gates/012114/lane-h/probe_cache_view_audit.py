"""Lane H read-only audit probe: who actually calls _cache_view, and when does it return None?

Replicates 225740 lane D's counter (monkeypatch attn._cache_view, count hit/miss) and
000158 lane G's counter, but keeps the CASE and the PREFIX-CACHE FLAG separate so the
two readings cannot be confused:

  arm 1  b1, prefix cache OFF (gate config: scripts/run_gate.py:475 --no-prefix-cache)
  arm 2  b1, prefix cache ON  (225740 lane D's config: paired_b1.py:47 enable_prefix_caching=True)
  arm 3  b8, prefix cache OFF (gate config)

No repo file is written; PYTHONDONTWRITEBYTECODE=1 must be set by the caller.
"""
import json
import os
import sys

REPO = "/data/home/lucasbai/code/mini-vllm"
MODEL = "/data/home/lucasbai/models/Qwen3-0.6B"

for var in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[var] = "8"
sys.path.insert(0, REPO)

import torch  # noqa: E402

torch.set_num_threads(8)
import mini_vllm.layers.attention as attn  # noqa: E402
from mini_vllm import LLMEngine, SamplingParams  # noqa: E402

GOLDEN = json.load(open(f"{REPO}/benchmarks/golden/golden.json"))["perf_cases"]
B1 = [list(GOLDEN["decode_b1"]["prompt_token_ids"])]
B8 = [list(p) for p in GOLDEN["decode_b8"]["prompt_token_ids"]]
SP = SamplingParams(temperature=0.0, max_tokens=3, ignore_eos=True)

CV = {"hit": 0, "miss": 0, "calls": 0}
ORIG = attn._cache_view


def counting(k_cache, v_cache, block_ids, length):
    out = ORIG(k_cache, v_cache, block_ids, length)
    CV["calls"] += 1
    CV["hit" if out is not None else "miss"] += 1
    return out


attn._cache_view = counting


def engine(prefix_cache: bool):
    return LLMEngine(
        MODEL, device="cpu", dtype="float32", max_model_len=2048,
        max_num_seqs=16, max_num_batched_tokens=2048, kvcache_block_size=32,
        num_kvcache_blocks=256, enforce_eager=True,
        enable_prefix_caching=prefix_cache,
    )


def run(eng, prompts, label):
    CV.update(hit=0, miss=0, calls=0)
    eng.generate([list(p) for p in prompts], SP, use_tqdm=False)
    row = {"arm": label, "calls": CV["calls"], "hits": CV["hit"], "miss_none": CV["miss"]}
    print(json.dumps(row), flush=True)
    return row


out = {"model": MODEL, "max_tokens": 3, "runs": []}

e_off = engine(False)
out["runs"].append(run(e_off, B1, "b1/prefix-off/run1"))
out["runs"].append(run(e_off, B1, "b1/prefix-off/run2-same-engine"))
out["runs"].append(run(e_off, B8, "b8/prefix-off"))

e_on = engine(True)
out["runs"].append(run(e_on, B1, "b1/prefix-on/run1"))
out["runs"].append(run(e_on, B1, "b1/prefix-on/run2-same-engine"))
out["runs"].append(run(e_on, B1, "b1/prefix-on/run3-same-engine"))

print("SUMMARY " + json.dumps(out["runs"]))
json.dump(out, open("/data/home/lucasbai/dsh_output/012114/lane-h/probe_cache_view_audit.json", "w"), indent=2)

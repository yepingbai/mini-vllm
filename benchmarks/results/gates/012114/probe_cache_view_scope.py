"""Reproduce the contested `_cache_view` counter at gate geometry (read-only).

Cycle 012114.  Question: what configuration produces "0 hit / 420 miss on each
of 5 runs (420 = 15 decode steps x 28 layers)", the reading ledger 225740
quoted as "0/2100" and cycle 000158 rewrote as a *b8 layer-step count*?

Gate geometry: Qwen3-0.6B fp32, max_model_len 2048, max_num_seqs 16,
max_num_batched_tokens 2048, kvcache_block_size 32, num_kvcache_blocks 256,
enforce_eager.  Cases exactly as benchmarks/bench_gate.py:case_specs() builds
them from benchmarks/golden/golden.json (decode_b1 = 1 prompt x 16 tokens,
decode_b8 = 8 prompts x 16 tokens).

Arms:
  b1 / prefix-off            (--no-prefix-cache, i.e. the gate)
  b1 / prefix-off, 5 runs    (five sequential requests on one engine)
  b1 / prefix-on   (engine default, 5 sequential requests -- 225740's probe)
  b8 / prefix-off            (the case 000158 blamed)
  b8 / prefix-on
"""
import json
import os
import sys

sys.path.insert(0, "/data/home/lucasbai/code/mini-vllm")
os.environ.setdefault("OMP_NUM_THREADS", "8")
os.environ.setdefault("MKL_NUM_THREADS", "8")

import torch  # noqa: E402

import mini_vllm.layers.attention as attn  # noqa: E402
from mini_vllm import LLM, SamplingParams  # noqa: E402

MODEL = "/data/home/lucasbai/models/Qwen3-0.6B"
GOLDEN = json.load(open("/data/home/lucasbai/code/mini-vllm/benchmarks/golden/golden.json"))
CASES = GOLDEN["perf_cases"]

stats = {"calls": 0, "hits": 0, "gathers": 0, "blocks": []}
_orig_view = attn._cache_view
_orig_gather = attn._gather_cached


def _view(*a, **k):
    stats["calls"] += 1
    ids = a[2] if len(a) > 2 else k.get("block_ids")
    if len(stats["blocks"]) < 40 and ids is not None:
        stats["blocks"].append(list(ids))
    out = _orig_view(*a, **k)
    if out is not None:
        stats["hits"] += 1
    return out


def _gather(*a, **k):
    stats["gathers"] += 1
    return _orig_gather(*a, **k)


attn._cache_view = _view
attn._gather_cached = _gather


def run(label, prompts, prefix, runs=1):
    stats.update(calls=0, hits=0, gathers=0, blocks=[])
    llm = LLM(
        MODEL,
        device="cpu",
        dtype="float32",
        max_model_len=2048,
        max_num_seqs=16,
        max_num_batched_tokens=2048,
        kvcache_block_size=32,
        num_kvcache_blocks=256,
        enforce_eager=True,
        enable_prefix_caching=prefix,
    )
    per_run = []
    try:
        for _ in range(runs):
            before = dict(stats)
            llm.generate(
                [list(t) for t in prompts],
                SamplingParams(temperature=0.0, max_tokens=16, ignore_eos=True),
                use_tqdm=False,
            )
            per_run.append(
                {
                    "calls": stats["calls"] - before["calls"],
                    "hits": stats["hits"] - before["hits"],
                    "gathers": stats["gathers"] - before["gathers"],
                }
            )
    finally:
        llm.exit()
    row = {
        "arm": label,
        "prefix_cache": prefix,
        "runs": runs,
        "n_seqs": len(prompts),
        "per_run": per_run,
        "calls": stats["calls"],
        "hits": stats["hits"],
        "misses": stats["calls"] - stats["hits"],
        "gathers": stats["gathers"],
        "first_tables": stats["blocks"][:4],
    }
    print(json.dumps(row, ensure_ascii=False))
    return row


rows = [
    run("b1 / prefix-off (gate), 1 run", [CASES["decode_b1"]["prompt_token_ids"]], False, 1),
    run("b1 / prefix-off (gate), 5 runs", [CASES["decode_b1"]["prompt_token_ids"]], False, 5),
    run("b1 / prefix-on (225740 probe), 5 runs", [CASES["decode_b1"]["prompt_token_ids"]], True, 5),
    run("b8 / prefix-off (gate)", CASES["decode_b8"]["prompt_token_ids"], False, 1),
    run("b8 / prefix-on (default)", CASES["decode_b8"]["prompt_token_ids"], True, 1),
]
out = "/data/home/lucasbai/dsh_output/012114/decision/cache_view_scope_probe.json"
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w") as fh:
    json.dump({"model": MODEL, "torch": torch.__version__, "rows": rows}, fh, indent=2)
print("wrote", out)

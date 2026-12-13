"""Which block table actually misses under prefix caching (read-only).

Cycle 012114, follow-up to probe_cache_view_scope.py.  The first probe counts
hits/misses but only keeps the first 40 tables, all from the run that hits, so
the *failing* table was never recorded.  This records, per run and per decode
call, the block ids handed to `_cache_view` plus whether it returned None, and
prints the distinct tables of each run.  Gate geometry, real Qwen3-0.6B.
"""
import json
import os
import sys

sys.path.insert(0, "/data/home/lucasbai/code/mini-vllm")
os.environ.setdefault("OMP_NUM_THREADS", "8")
os.environ.setdefault("MKL_NUM_THREADS", "8")

import mini_vllm.layers.attention as attn
from mini_vllm import LLM, SamplingParams

MODEL = "/data/home/lucasbai/models/Qwen3-0.6B"
GOLDEN = json.load(open("/data/home/lucasbai/code/mini-vllm/benchmarks/golden/golden.json"))
PROMPT = GOLDEN["perf_cases"]["decode_b1"]["prompt_token_ids"]

state = {"run": 0, "seen": {}}
_orig = attn._cache_view


def _view(*a, **k):
    ids = a[2] if len(a) > 2 else k.get("block_ids")
    length = a[3] if len(a) > 3 else k.get("length")
    out = _orig(*a, **k)
    key = (state["run"], tuple(ids), int(length), out is not None)
    state["seen"].setdefault(key, 0)
    state["seen"][key] += 1
    return out


attn._cache_view = _view
llm = LLM(
    MODEL, device="cpu", dtype="float32", max_model_len=2048, max_num_seqs=16,
    max_num_batched_tokens=2048, kvcache_block_size=32, num_kvcache_blocks=256,
    enforce_eager=True, enable_prefix_caching=True,
)
rows = []
try:
    for run_id in (1, 2, 3):
        state["run"] = run_id
        llm.generate([list(PROMPT)], SamplingParams(temperature=0.0, max_tokens=16,
                                                    ignore_eos=True), use_tqdm=False)
        tables = {}
        for (r, ids, length, hit), n in state["seen"].items():
            if r != run_id:
                continue
            tables.setdefault((ids, length), {"hits": 0, "misses": 0})
            tables[(ids, length)]["hits" if hit else "misses"] += n
        rows.append({
            "run": run_id,
            "calls": sum(t["hits"] + t["misses"] for t in tables.values()),
            "hits": sum(t["hits"] for t in tables.values()),
            "misses": sum(t["misses"] for t in tables.values()),
            "tables": [
                {"block_ids": list(ids), "length": length, "hits": t["hits"],
                 "misses": t["misses"]}
                for (ids, length), t in sorted(tables.items(), key=lambda kv: kv[0][0])
            ],
        })
finally:
    llm.exit()
out = "/data/home/lucasbai/dsh_output/012114/decision/prefix_on_tables_probe.json"
json.dump({"model": MODEL, "prompt_tokens": len(PROMPT), "rows": rows},
          open(out, "w"), indent=1)
print(json.dumps(rows, indent=1))
print("wrote", out)

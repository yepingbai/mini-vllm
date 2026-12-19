"""Direct measurement of the non-model Python surface of a decode step.

Idea: keep the whole engine path (schedule -> prepare_decode/sample/seeds/bans
-> run -> sampler -> postprocess) but replace ModelRunner.run_model with a stub
that returns the logits from the last real step.  The remaining step time is the
engine's own per-step work: python bookkeeping + the handful of tiny tensor ops
in the sampler/prepare_* helpers.  Read-only: only monkeypatches at runtime.
"""
import json
import os
import statistics
import sys
import time

os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
sys.path.insert(0, "/data/home/lucasbai/code/mini-vllm")

import torch  # noqa: E402

torch.set_num_threads(8)

from mini_vllm.engine.model_runner import ModelRunner  # noqa: E402
from mini_vllm import LLMEngine, SamplingParams  # noqa: E402

GOLDEN = "/data/home/lucasbai/code/mini-vllm/benchmarks/golden/golden.json"


def case_prompts(name):
    d = json.load(open(GOLDEN))
    p = d["perf_cases"][name]["prompt_token_ids"]
    return [list(t) for t in p] if isinstance(p[0], list) else [list(p)]


def make_engine(prompts):
    return LLMEngine(
        model="/data/home/lucasbai/models/Qwen3-0.6B",
        dtype="float32",
        device="cpu",
        max_num_seqs=16,
        max_model_len=2048,
        max_num_batched_tokens=2048,
        kvcache_block_size=32,
        num_kvcache_blocks=256,
        enforce_eager=True,
        enable_prefix_caching=True,
    )


def run_case(name, n_steps=20, warm=2):
    eng = make_engine(None)
    sp = SamplingParams(temperature=0.0, max_tokens=512)
    for p in case_prompts(name):
        eng.add_request(p, sp)

    # 1) real steps to fill the cache and grab a shape-correct logits tensor
    real = []
    holder = {}
    orig = ModelRunner.run_model

    def spy(self, input_ids, positions, is_prefill=False):
        out = orig(self, input_ids, positions, is_prefill)
        holder["logits"] = out
        return out

    ModelRunner.run_model = spy
    for i in range(warm + n_steps):
        t0 = time.perf_counter()
        eng.step()
        dt = (time.perf_counter() - t0) * 1e3
        if i >= warm:
            real.append(dt)
    ModelRunner.run_model = orig

    # 2) stub steps: everything except the transformer body
    cached = holder["logits"].detach().clone()

    def stub(self, input_ids, positions, is_prefill=False):
        return cached

    ModelRunner.run_model = stub
    stub_ms = []
    for i in range(n_steps):
        t0 = time.perf_counter()
        eng.step()
        dt = (time.perf_counter() - t0) * 1e3
        stub_ms.append(dt)
    # 3) stub steps + stub sampler: isolates python bookkeeping from argmax/where
    from mini_vllm.layers import sampler as sampler_mod
    smp = sampler_mod.Sampler
    real_fwd = smp.forward
    held = {}

    def fwd_spy(self, logits, *a, **kw):
        out = real_fwd(self, logits, *a, **kw)
        held["tok"] = out
        return out

    smp.forward = fwd_spy
    for _ in range(2):
        eng.step()
    tok_cached = held["tok"]

    def fwd_stub(self, logits, *a, **kw):
        return tok_cached

    ModelRunner.run_model = stub
    smp.forward = fwd_stub
    bare_ms = []
    for i in range(n_steps):
        t0 = time.perf_counter()
        eng.step()
        bare_ms.append((time.perf_counter() - t0) * 1e3)
    smp.forward = real_fwd
    ModelRunner.run_model = orig

    return {
        "bare_step_ms": statistics.median(bare_ms),
        "sampler_ms": statistics.median(stub_ms) - statistics.median(bare_ms),
        "case": name,
        "real_step_ms": statistics.median(real),
        "stub_step_ms": statistics.median(stub_ms),
        "stub_frac_of_real": statistics.median(stub_ms) / statistics.median(real),
        "stub_steps": [round(x, 4) for x in stub_ms],
        "real_steps": [round(x, 4) for x in real],
        "logits_shape": list(cached.shape),
    }


if __name__ == "__main__":
    out = {"cases": []}
    for case in ("decode_b1", "decode_b8"):
        try:
            out["cases"].append(run_case(case))
        except Exception as e:  # noqa: BLE001
            out["cases"].append({"case": case, "error": repr(e)})
        print(json.dumps(out["cases"][-1])[:400], flush=True)
    json.dump(out, open(os.path.join(os.path.dirname(__file__), "noop.json"), "w"), indent=1)

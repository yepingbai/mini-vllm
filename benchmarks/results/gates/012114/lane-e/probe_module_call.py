"""Read-only probe: the one python lever outside mini_vllm/engine/*.py.

A decode step calls ``self.model(input_ids, positions)``, i.e. ``nn.Module.__call__``
for the model *and* for every nested layer/attention/MLP module.  That hook
machinery is pure python and is charged to the tensor-side region of
probe_python_share.py, so it is the only per-step python cost that probe cannot
see.  This probe prices it in place: while a real decode step is in flight (its
Context still installed), replay the *same* tensors through

  A: model(input_ids, positions)          -- what the engine does
  B: model.forward(input_ids, positions)  -- same kernel calls, no __call__ hooks

interleaved, min of N, and report the delta plus a bit-exactness check
(max |logit_A - logit_B|).  The replay writes the same KV slots with the same
values, so the step it instruments still returns its original token.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

REPO = Path("/data/home/lucasbai/code/mini-vllm")
GOLDEN = json.loads((REPO / "benchmarks/golden/golden.json").read_text())
MODEL = "/data/home/lucasbai/models/Qwen3-0.6B"
THREADS = 8
ROUNDS = 9

os.environ["OMP_NUM_THREADS"] = str(THREADS)
os.environ["MKL_NUM_THREADS"] = str(THREADS)
os.environ["OPENBLAS_NUM_THREADS"] = str(THREADS)
os.environ["NUMEXPR_NUM_THREADS"] = str(THREADS)
sys.path.insert(0, str(REPO))

import torch  # noqa: E402

torch.set_num_threads(THREADS)
torch.set_num_interop_threads(1)

from mini_vllm import LLMEngine, SamplingParams  # noqa: E402
from mini_vllm.engine import model_runner as mr_mod  # noqa: E402

pc = time.perf_counter
STATE = {"armed": False, "taken": 0, "rounds": [], "case": None}


def case_prompts(name: str) -> list[list[int]]:
    p = GOLDEN["perf_cases"][name]["prompt_token_ids"]
    return [list(t) for t in p] if isinstance(p[0], list) else [list(p)]


def build_engine() -> LLMEngine:
    return LLMEngine(
        MODEL, device="cpu", dtype="float32", max_model_len=2048, max_num_seqs=16,
        max_num_batched_tokens=2048, kvcache_block_size=32, num_kvcache_blocks=256,
        enforce_eager=True, enable_prefix_caching=True,
    )


original_run_model = mr_mod.ModelRunner.run_model


def patched_run_model(self, input_ids, positions, is_prefill):
    if STATE["armed"] and not is_prefill and STATE["taken"] < 2:
        STATE["taken"] += 1
        a_ms, b_ms, s_call_ms, s_fwd_ms = [], [], [], []
        diff = None
        with torch.inference_mode():
            for _ in range(ROUNDS):
                t0 = pc()
                logits_a = self.model(input_ids, positions)
                a_ms.append((pc() - t0) * 1e3)
                t0 = pc()
                logits_b = self.model.forward(input_ids, positions)
                b_ms.append((pc() - t0) * 1e3)
                diff = float((logits_a - logits_b).abs().max())
                temps = torch.zeros(logits_a.size(0), dtype=torch.float32)
                t0 = pc()
                self.sampler(logits_a, temps)
                s_call_ms.append((pc() - t0) * 1e3)
                t0 = pc()
                self.sampler.forward(logits_a, temps)
                s_fwd_ms.append((pc() - t0) * 1e3)
        STATE["rounds"].append({
            "case": STATE["case"],
            "batch": int(input_ids.size(0)),
            "module_call_ms": min(a_ms),
            "forward_ms": min(b_ms),
            "delta_ms": min(a_ms) - min(b_ms),
            "sampler_call_ms": min(s_call_ms),
            "sampler_forward_ms": min(s_fwd_ms),
            "max_abs_logit_diff": diff,
        })
    return original_run_model(self, input_ids, positions, is_prefill)


mr_mod.ModelRunner.run_model = patched_run_model


def main() -> None:
    engine = build_engine()
    for name in ("decode_b1", "decode_b8"):
        engine.generate(case_prompts(name),
                        SamplingParams(temperature=0.0, max_tokens=8, ignore_eos=True),
                        use_tqdm=False)
    for name in ("decode_b1", "decode_b8"):
        STATE.update({"armed": True, "taken": 0, "case": name})
        engine.generate(case_prompts(name),
                        SamplingParams(temperature=0.0, max_tokens=6, ignore_eos=True),
                        use_tqdm=False)
        STATE["armed"] = False
    engine.exit()
    out = {"rounds": STATE["rounds"]}
    for name in ("decode_b1", "decode_b8"):
        rs = [r for r in STATE["rounds"] if r["case"] == name]
        if rs:
            out[name] = {
                "module_call_ms": min(r["module_call_ms"] for r in rs),
                "forward_ms": min(r["forward_ms"] for r in rs),
                "delta_ms": min(r["delta_ms"] for r in rs),
                "max_abs_logit_diff": max(r["max_abs_logit_diff"] for r in rs),
            }
    text = json.dumps(out, indent=2)
    print(text)
    Path("/data/home/lucasbai/dsh_output/012114/lane-e/module_call.json").write_text(text + "\n")


if __name__ == "__main__":
    main()

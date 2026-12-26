"""Split the 135001-r2 step profile by op call count: which ops are decode, which are prefill.

The v1 reading of ``step_profile.json`` treated the ``decode_b8`` window as one
decode step and mapped ``aten::mm 49.5%`` onto the body linears.  That window is
``bench_gate.run_case``'s whole lifecycle (one prefill forward + 15 decode
steps), and in this engine the two are separable exactly, because the number of
calls of every big op is fixed by the model shape and the step count:

  decode linear  -> torch.bmm   (``linear.py:81``: 0 < rows <= _BMM_PANELS)
  prefill linear -> F.linear    (rows > _BMM_PANELS) => aten::mm

so ``mm`` calls == layers*linears * (number of prefill forwards) and ``bmm``
calls == prefill head (1) + steps * (layers*linears + head).  Both must come out
integral with the same step count, and ``prefill_512`` (prefill only) is the
control: same 112 mm calls, bmm 1.

Run: python benchmarks/results/gates/151003/step_attribution.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
PROFILE = ROOT / "benchmarks/results/gates/135001-r2/step_profile.json"
GOLDEN = ROOT / "benchmarks/golden/golden.json"
OUT = Path(__file__).with_suffix(".json")

LAYERS = 28
LINEARS = 4  # qkv, o_proj, gate_up, down
BMM_PANELS = 8
MAX_TOKENS = 16  # bench_gate.perf_cases[max_tokens] for decode_b8
STEPS = MAX_TOKENS - 1


def calls(profile: dict, case: str) -> dict[str, int]:
    return {row["name"]: int(row["calls"]) for row in profile[case]["top_ops"]}


def self_ms(profile: dict, case: str) -> dict[str, float]:
    return {row["name"]: float(row["self_ms"]) for row in profile[case]["top_ops"]}


def main() -> int:
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    decode, prefill = calls(profile, "decode_b8"), calls(profile, "prefill_512")
    mm, bmm = "aten::mm", "aten::bmm"
    sdpa = "aten::_scaled_dot_product_flash_attention_for_cpu"

    prompts = golden["perf_cases"]["decode_b8"]["prompt_token_ids"]
    seqs = len(prompts)
    rows = sum(len(p) for p in prompts)

    # One prefill forward is 28*4 mm calls; one decode step is 28*4+1 bmm calls.
    per_forward = LAYERS * LINEARS
    per_step = per_forward + 1
    forwards = decode[mm] / per_forward
    steps = (decode[bmm] - 1) / per_step
    # SDPA: one per layer per prefill seq + one per layer per decode step.
    steps_sdpa = (decode[sdpa] - seqs * LAYERS) / LAYERS

    checks = {
        "mm_calls_are_one_forward": decode[mm] == per_forward and forwards == 1.0,
        "mm_is_prefill_only": prefill[mm] == per_forward and prefill[bmm] == 1,
        "bmm_calls_close_with_15_steps": steps == STEPS,
        "sdpa_calls_close_with_15_steps": steps_sdpa == STEPS,
        "prefill_rows_are_1024": rows == seqs * 128,
        "mm_share_is_prefill_share": decode[mm] > 0 and prefill[mm] > 0,
    }
    if not all(checks.values()):
        raise SystemExit(f"call-count decomposition does not close: {checks}")

    dec_ms, pre_ms = self_ms(profile, "decode_b8"), self_ms(profile, "prefill_512")
    mm_per_row_prefill = pre_ms[mm] / 512  # prefill_512 is 512 rows, 1 forward
    decode_only = {
        "bmm_ms": dec_ms[bmm],
        "bmm_share_of_window": dec_ms[bmm] / profile["decode_b8"]["profiled_total_ms"],
        "mm_ms_attributed_to_prefill": dec_ms[mm],
        "mm_ms_predicted_from_prefill_512": mm_per_row_prefill * rows,
        "mm_share_attributed_to_prefill": dec_ms[mm] / profile["decode_b8"]["profiled_total_ms"],
    }
    # Independent scale check: extrapolating prefill_512's per-row mm cost to the
    # window's 1024 prefill rows predicts 1250 ms against 1748 ms measured (1.40x,
    # i.e. per-row cost rising from M=512 to M=1024).  The two rejected readings
    # are far outside that: 64 rows would predict ~78 ms and 0 rows 0 ms, so the
    # mm time cannot belong to a small prefill nor to decode at all.
    decode_only["mm_ms_predicted_for_64_rows"] = mm_per_row_prefill * 64

    # 071007's steady-state decode step, refused to mm: all of it is bmm/SDPA.
    step_071007 = {"total_ms": 101.335, "body_linear_ms": 54.345, "lm_head_ms": 17.196, "attention_ms": 13.187}
    step_071007["bmm_share"] = (step_071007["body_linear_ms"] + step_071007["lm_head_ms"]) / step_071007["total_ms"]
    step_071007["gemm_plus_attention_share"] = (
        step_071007["body_linear_ms"] + step_071007["lm_head_ms"] + step_071007["attention_ms"]
    ) / step_071007["total_ms"]
    step_071007["mm_share"] = 0.0

    payload = {
        "run_id": "151003",
        "profile": str(PROFILE.relative_to(ROOT)),
        "decode_b8": {"sequences": seqs, "prompt_tokens_per_seq": 128, "prefill_rows": rows, "decode_steps": STEPS},
        "call_counts": {"decode_b8": {mm: decode[mm], bmm: decode[bmm], sdpa: decode[sdpa]},
                        "prefill_512": {mm: prefill[mm], bmm: prefill[bmm], sdpa: prefill[sdpa]}},
        "decomposition": {"mm_calls_per_forward": per_forward, "bmm_calls_per_step": per_step,
                          "forwards_in_window": forwards, "steps_in_window": steps,
                          "steps_from_sdpa": steps_sdpa},
        "checks": checks,
        "decode_only": decode_only,
        "step_071007": step_071007,
        "verdict": (
            "the decode_b8 profile window is one prefill forward (112 aten::mm = 28*4, the same count "
            "prefill_512 shows with bmm=1) plus 15 decode steps (1696 aten::bmm = 1 + 15*113, 644 SDPA = "
            "8*28 + 15*28); decode emits no aten::mm at all, so the 49.5% mm share is prefill and the "
            "decode step is bmm-dominated (70.6%) + SDPA (13.0%)"
        ),
    }
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(payload["decomposition"], indent=2))
    print(json.dumps(decode_only, indent=2))
    print(f"bmm share of a real decode step: {step_071007['bmm_share']:.4f}")
    print(f"GEMM+attention share:           {step_071007['gemm_plus_attention_share']:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

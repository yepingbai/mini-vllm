# Cycle 170725 — the panel table is real, and half of it survives the engine

## What was approved

One proposal of eight, `gemm-linear-170725`: replace `_linear`'s panel count
(`mini_vllm/layers/linear.py`) with `_panel_count(rows, weight)`, so the decode
`bmm` batch is chosen from the row count as well as the weight size — 4 panels
for the 622 MB `[151936, 1024]` head above one row, 16 everywhere else, with a
16 → 8 → 4 divisibility fallback.

The isolation measurement behind it, on the model's exact 2.384 GB of fp32
weights as 28 distinct per-layer tensors plus the head at 8 threads, plans
interleaved round-robin, medians of 5–8 rounds, every arm separated:

| shape | rows | P4 | P8 (shipped) | P16 |
|---|---|---|---|---|
| head 151936x1024 | 1 | 14.27 | 11.52 | **10.90** |
| head 151936x1024 | 8 | **23.33** | 38.43 | 43.07 |
| 4 per-layer weights x 28 | 1 | 52.44 | **35.83** | 35.69 |
| 4 per-layer weights x 28 | 8 | 60.90 | 58.77 | **52.63** |

Max |diff| against `F.linear` is exactly `0.0` for all five real shapes at rows
1 and 8 under 4, 8 and 16 panels, so the change cannot move a token — which the
accuracy sweep then confirmed independently.

## What the gate said

`scripts/run_gate.py --baseline-ref prerelease --candidate-repo . --model
/data/home/lucasbai/models/Qwen3-0.6B --reps 1 --rounds 4 --accuracy`, run alone
(no subagent, no microbenchmark) between 17:21 and 17:26.

| round | start order | decode_b8 | decode_b1 | prefill_512 | perf_index |
|---|---|---|---|---|---|
| 1 | baseline-first | 1.0666 | 1.0357 | 1.0302 | 1.0440 |
| 2 | baseline-first | 1.0648 | 1.0341 | 1.0097 | 1.0359 |
| 3 | candidate-first | 1.0053 | 1.0287 | 1.0207 | 1.0182 |
| 4 | candidate-first | 1.0154 | 1.0435 | 1.0205 | 1.0264 |

Pooled medians: `perf_index = 1.0277828306106862`, `passed: false`,
`failure_reasons: ["perf_index=1.028<1.03"]`. Required product `1.03^3 =
1.092727`; delivered `1.08586`. Accuracy: **12/12 exact**, token agreement
1.0000, invalid 0. Full suite on the candidate: **1031 passed**.

Per-case medians moved the right way in the right shape: `decode_b8` 78.57 →
80.80 tok/s, `decode_b1` 15.78 → 16.33 tok/s, prefill TTFT flat within noise.
The two rounds that started baseline-first read 1.044 / 1.036; the two that
started candidate-first read 1.018 / 1.026 — the same order effect this box has
shown all day, but every single round is above 1.0, which the 4-round median
rule requires and which no earlier rejected round of this lane managed.

## Why it did not land

The isolated GEMM saving promised −3.37 ms of a 61.398 ms b1 step and −6.14 ms
of a 99.542 ms b8 step, i.e. 1.058 / 1.066. The engine delivered 1.035 / 1.028.
So **roughly half** of the isolated saving survives contact with the step — which
is precisely the downside the proposal declared ("1.02, not 1.00: if only half
the GEMM saving survives"). The lever is real, direction-consistent and
value-safe; it is not worth 1.03 on its own.

Per the cycle contract, a gate that does not clear the bar does not merge:
`prerelease` stayed at `1dca331` and the work stays on
`bench-dev-improved-170725-agent1` at `807d44d`.

## Honest reading of the arithmetic

This is the closest any round has come since `172002` (1.0436 accepted): the
highest `perf_index` ever recorded by a rejected round, against 1.01382
(`124848`) and 1.00724 (`114408`) previously. It also settles a question the
archive left open — PERF_TREND rows 30/38/39 priced the "rows-aware panel stack"
at 1.021–1.032 and rejected it as a two-variable bundle; measured in-engine it
is one dispatch rule worth 1.028, so the earlier estimate was right and the
"two variables" objection was not the binding one.

A passing round now needs the decode side to carry ~1.0927 of product on its
own, because prefill is structurally pinned near 1.00. The remaining named
decode work is in the queued (deferred) proposals: the dense KV mirror is
already in (`172002`), the attention lane is closed by measurement at a 1.0211
ceiling, and the panel table is now measured at 1.028. That leaves quantization
(ground the charter forbids) or a stacking round, which the one-variable rule
does not permit.

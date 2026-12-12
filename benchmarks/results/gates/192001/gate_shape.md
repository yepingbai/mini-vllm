# Gate shape — cycle 192001 (no gate run)

Single variable: **decode-path ATen dispatch count** — merge `Qwen3Attention`'s
`q_norm` + `k_norm` + both `apply_rotary_emb` calls into one call each over the
leading `NH+NKV` rows of the qkv buffer.

Gate was **not run**. The measured ceiling is below the 1.03 bar (escape clause).

## Measured ceiling

Interleaved A/B, min of 9 repeats per arm, alternating order, on the final code.
Timed region: `qkv_proj → q/k RMSNorm → RoPE` per layer, attention module
stubbed, scaled by 28 layers.

| step | saving/step | step time | case ratio |
| --- | --- | --- | --- |
| decode_b1 | +1.77 / 2.80 / 3.28 ms | 61.95 ms | 1.029 / 1.047 / 1.056 |
| decode_b8 | +2.36 / 2.80 / 3.66 ms | 112.3 ms | 1.021 / 1.026 / 1.034 |
| prefill_512 | 0 (guarded) | 379 ms | 1.0001 (timing noise; the guarded path is dispatch-identical, not a bit-exactness claim at T=512) |

`perf_index = (b1·b8 × 1.0001)^(1/3) = 1.017–1.030` over the three timing rounds

Case ratios are `step/(step − saving)`, the form the gate computes, not
`1 + saving/step`. Normalising on the reopen-rule-2 step of 63.4455 ms instead
of this round's 61.95 ms gives b1 1.029–1.055 and index 1.017–1.029; the
conclusion does not depend on which denominator is used.

Dispatch count per layer: **49 → 36** (−13; −364 per decode step).

## Why the ceiling is sub-bar, structurally

Prefill is pinned near 1.0001 and the index is the geometric mean of all three
cases, so clearing 1.03 requires `b1·b8 ≥ 1.03³/1.0001 = 1.0926`. This lever
delivers at most 1.0915 (the most favourable round), short by 0.1% — so it is
sub-bar on every reading, not only on the conservative one. Decode-only work is simply not measurable by this instrument at
this magnitude — a finding recorded as CLOSED_DOORS #14, with the requeue being
the instrument fix rather than the lever.

Three independent timing runs gave b1/b8 savings of 1.77/2.36, 2.80/2.80 and
3.28/3.66 ms; even the top of that range is index 1.0241, so the verdict does
not depend on which run you believe.

## The reason the candidate is not merged

Applied unconditionally, the merge **regresses prefill**: at T=512 the `q|k`
block is a stride-3072 view of the 32-head buffer and the strided read costs
more than the saved dispatches.

| T | split | merged | delta |
| --- | --- | --- | --- |
| 1 | 0.3834 ms/layer | 0.3202 | +1.77 ms/step |
| 8 | 0.8891 | 0.8049 | +2.36 ms/step |
| 128 | 6.5352 | 6.8659 | −0.04 ms/step |
| 512 | 17.2511 | 19.0963 | **−51.7 ms/step** |

At T=512 that is TTFT 379 → 431 ms → prefill ratio ≈ 0.88, which breaches the
0.95 floor and would have produced a hard gate failure. A `T ≤ 8` guard removes
the regression completely: above it the code path is unchanged, and dispatch
counts are identical (39 → 39).

## Correctness evidence (for the held-back candidate)

- `torch.equal` True for q, k, v and the layer output on 6 of 6 configurations
  (T=1/2/8 × `use_qk_norm` true/false), `maxdiff 0.0`.
- Real Qwen3-0.6B: **12/12 exact, token_agreement 1.0000** with the merge live
  (`accuracy.json`).
- 472 tests green with the candidate applied (468 baseline + 4 new pin tests).
- Pin-test bites: swapping the q/k rows of the combined norm weight fails 3 of 4
  tests; removing the `T ≤ 8` guard fails the dispatch-ceiling test.

## What landed instead

`tests/test_dashboard.py` — the test banned the bare substring `"nan"`, so
cycle 191001's commit subject (`...stale governance citations...`, containing
`gover·nan·ce`) left `prerelease` with a **red test**, which would fail the
pytest-green precondition of every later gate. The check now requires `nan` to
be a standalone numeric token.

## Reproduce

```
python benchmarks/results/gates/192001/probe_merge_ceiling.py
python benchmarks/results/gates/192001/probe_bit_exactness.py
python benchmarks/results/gates/192001/probe_prefill_crossover.py
git apply --check benchmarks/results/gates/192001/candidate_dispatch_merge.patch
```

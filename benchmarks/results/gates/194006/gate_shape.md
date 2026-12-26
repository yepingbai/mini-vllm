# Cycle 194006 — gate shape: not gated (no timed path changed)

## What changed

Documentation and evidence only, plus one pure test file:

- `README.md:17` — the KV-fit bullet attributed the guarantee to the config-stage
  check, which only fires for `0 < num_kvcache_blocks < min`; the `-1` default and
  an explicit `0` both bypass it. It now names the unconditional re-check at
  `model_runner.py:222` after auto-sizing, and keeps the `add_request`
  `len(prompt) >= max_model_len` bound as the separate protection it is.
- `docs/CLOSED_DOORS.md` row 14 — four defects (requirement `1.0927` instead of
  `1.03³/1.0001 = 1.0926`; a single unlabelled b1 ratio against a 61.95 ms step
  when three rounds were measured; "T=128/512 bit-identical" contradicting the
  same row's "prefill pinned at 1.0001"; `472 tests` not saying 468 baseline + 4
  candidate pins).
- `benchmarks/results/gates/192001/` — the same defects in that cycle's prose,
  including "14 fewer dispatches / 392 per step" against its own field of
  `-13` / `-364`.
- `tests/test_kv_mirror_alloc.py` — two allocation-free pins on the real
  `allocate_kv_mirror`, which had **zero** test coverage despite being the sole
  producer of the KV mirror.

`git diff --name-only` touches nothing under `mini_vllm/`. There is no timed-path
change to measure, so no gate was run: gating a docs-only diff can only sample
the A/A null (2.6 pp pooled sd, 17.4% false-accept at the 1.03 bar).

## The correction that mattered most

My first draft of the README fix was refuted by review. It claimed the KV-fit
property was guaranteed by the `add_request` prompt bound "regardless of
`num_kvcache_blocks`". That is false: `llm_engine.py:78` only bounds the prompt,
while decode may grow to *exactly* `max_model_len`, which needs
`ceil(max_model_len / block_size)` blocks. The guarantee really is the
unconditional raise at `model_runner.py:222`. The wording that landed is the
second draft. A confidently wrong docs fix would have been worse than the vague
text it replaced.

## Row 14, recomputed on both denominators

Case ratios are `step/(step − saving)` — the form the gate computes — not
`1 + saving/step`. The three measured rounds are b1 `+1.77 / 2.80 / 3.28 ms` on
61.95 ms and b8 `+2.36 / 2.80 / 3.66 ms` on 112.3 ms:

| round | b1 | b8 | b1·b8 | index |
|---|---|---|---|---|
| least favourable | 1.029 | 1.021 | 1.051 | 1.017 |
| middle | 1.047 | 1.026 | 1.074 | 1.024 |
| most favourable | 1.056 | 1.034 | 1.0915 | 1.030 |

The bar needs `b1·b8 ≥ 1.0926`, so even the most favourable round falls **0.1%
short**, and the index stays under 1.03 in every round. Normalising on the
reopen-rule-2 step of 63.4455 ms instead gives b1 1.029–1.055 and index
1.017–1.029 — the same verdict. The row is sub-bar on every reading, which is a
stronger statement than the single unlabelled ratio it carried before.

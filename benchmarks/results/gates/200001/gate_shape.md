# Cycle 200001 — per-request seed (no gate)

Branch `bench-dev-improved-200001-agent1` from `prerelease` @ `a54cdb6`.
Approved proposal `seed-200001` (1 of 8). Decision: **rejected**, `perf_index = 1.0000`,
8 versions stand.

## Why no gate was run

The gate's workload never sets a seed. With `seed=None` on every row,
`prepare_seeds` returns `None` and `Sampler.forward` takes

```python
samples = torch.multinomial(probs, num_samples=1).squeeze(1)
```

which is the pre-change line, byte for byte. `_seeded_multinomial` is reachable only
from the `else` branch. `seeds is None` is a test on the argument, not on a tensor, so
there is no sync, no graph break and no change to the global RNG stream on the timed
path.

This is gate-inert **by construction**, but not free: `prepare_seeds` still runs a
host-side list comprehension over the batch every step. Measured on the landed code,
20 000 iterations at batch 8: **1.300 µs/step**, i.e. 0.00210 % of the 61.95 ms `b1`
step, ratio 0.999979. At four significant figures that cannot move `perf_index`, so a
gate run would have burned 235 s to report noise.

| case | step | added | ratio |
| --- | --- | --- | --- |
| `decode_b1` | 61.95 ms | 0.0013 ms | 0.999979 |
| `decode_b8` | 112.3 ms | 0.0013 ms | 0.999988 |

## The defect this cycle caught

The patch as stored in `.orchestrator/proposals/seed-194006.json` had

```python
return self._to_device(values, torch.int64), seeds
```

`seeds` does not exist in that scope, and the caller binds one name to the result, so
**every seeded request would have raised `NameError`**. The previous run's determinism
proof had been executed against a corrected copy, not against the stored text — the
proposal said "patch applies, 56 tests pass", both true, because the suite only
exercises the unseeded path. Corrected to `return self._to_device(values, torch.int64)`
before construction and pinned by
`tests/test_sampler_seed.py::test_prepare_seeds_returns_a_tensor_or_none_never_a_tuple`.

## Correctness evidence

| property | evidence |
| --- | --- |
| replayable | same seed set on a batch of 8 replays byte-identically |
| batch-independent | a fixed row alone and at position 1 of a 3-row batch returns the same token, 5/5 trials — impossible on the old shared stream |
| global stream untouched | `torch.get_rng_state()` byte-identical after a seeded draw; advances after an unseeded one |
| mixed batch | a row marked `-1` inside a partly seeded batch draws from the global stream |
| greedy | returns argmax, never constructs a generator |
| validation | negative / `> 2**63-1` / bool / float / str rejected; `0` and `2**63-1` accepted; `seed + n - 1` overflow rejected where `n` is known |
| candidates | `n>1` yields `seed, seed+1, seed+2`, i.e. distinct per candidate, replayable, candidate 0 reuses the original object |

Mutation matrix on a copy of the tree, each mutant run against the new test file:

| mutant | result |
| --- | --- |
| drop the per-row generator | FAILED `test_seeded_rows_leave_the_global_stream_untouched` |
| restore the tuple return | FAILED `test_prepare_seeds_returns_a_tensor_or_none_never_a_tuple` |
| collapse the candidate offset | FAILED `test_candidates_of_one_request_get_distinct_seeds` |
| ignore `seeds` entirely | FAILED `test_seeded_rows_leave_the_global_stream_untouched` |

Unmutated copy: 11 passed. Full suite on the branch: **504 passed** (493 baseline + 11).

## Proposals received (8) and why the other 7 were not approved

| lane | outcome |
| --- | --- |
| `perf` | lever set empty; no single change reaches `b1*b8 >= 1.0926` |
| `mem` | no mirror defect on the timed path; budget 300 MiB gives `rows=8` = exactly b8's need, threshold 280.0 MiB, ceiling 0.0 ms. Real finding is fragility: a budget ≤ 279 MiB silently deletes the booked b8 gain (ratio 1.1122) with no test failing |
| `gov` | reopen rule 2's normalizer is ambiguous; same-run wording proposed and verified verdict-preserving (row 14 stays 1.017–1.030 / 1.017–1.029). Also: `SCHEDULED_CYCLE_PROMPT.md:177` "新版本免重建" is now false — `live.html` embeds a seed and `prelease_publish --check` reports it stale per version |
| `mth` | expected noise-accepts among the 8 versions ≈ 4; `2.112×` is a chained gate ratio, not an end-to-end speed-up; would rather see one base↔tip endpoint A/B than `--reps 1→3` |
| `corr` | review of `771dd0a` / `a54cdb6` |
| `tool` | `scripts/check_evidence.py` prototype over all historical gate dirs |
| `docs` | stale statements after the dashboard change |
| `seed` | this cycle's approved item |

None of the other seven was construction-ready inside the round; all are recorded as
follow-ups in `no_gate.json` rather than folded into this commit, because each is a
separate variable (governance text, evidence tooling, claims wording).

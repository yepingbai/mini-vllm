# Cycle 193007 — gate shape: not gated (zero effect on every gate case)

## Why this is a no_gate cycle and not a failed gate

The single variable is the detokenizer's `min_tokens` floor scan. The gate
workload draws with `SamplingParams` defaults — `min_tokens=0`, `stop=None` — so
`IncrementalDetokenizer.update()` never enters its stop block. `_floor`'s first
statement is

```python
if self.min_tokens <= 0:
    return 0
```

which is the whole call on every gate step, before and after this change. The
memo fields live below that early return and are never read or written by the
gate workload. The effect on `decode_b1`, `decode_b8` and `prefill_512` is
therefore exactly zero by construction, not a small measurement.

Running the gate here would not test the change. It would sample the A/A null,
whose pooled sd is 2.6 pp with a 17.4% false-accept rate at the 1.03 bar — the
one way a cycle with no timed-path effect can manufacture a "win". So no gate
time was burned, which is the escape clause's intent.

## Where the win actually is

Cost removed per generated token, real Qwen3-0.6B tokenizer, interleaved
min-of-5, 3000 tokens:

| `min_tokens` | before (µs/step) | after (µs/step) | reduction |
|---|---|---|---|
| 0 | 0.233 | 0.235 | unchanged (early return) |
| 1 | 0.879 | 0.660 | 1.3x |
| 6 | 3.055 | 0.664 | 4.6x |
| 64 | 22.914 | 0.733 | 31x |
| 512 | 155.219 | 0.782 | 198x |
| 2048 | 244.294 | 0.916 | 266x |

The old cost was `O(min_tokens)` per step for a value that never had to shrink.

## Correctness gate that replaced the perf gate

Two independent differential runs against the pre-memoisation implementation on
the real tokenizer, comparing floor value, emitted text and `finished_by_stop` at
every single step:

- 18,000 comparisons (3000 steps × 6 `min_tokens`) — 0 divergences
- 37,104 comparisons (5 texts × 6 `min_tokens` × 4 stop sets) — 0 divergences

Both halves of the fix are load-bearing and both are bitten:
deleting the `_commit` invalidation suppresses a legal stop after a full
re-decode (`finished_by_stop False`, `'ac'` vs `'a'`); caching unconditionally
fires a stop inside the protected window (floors `0,0,0` vs `0,1,2`).

## Side fix carried in this cycle

`tests/test_dashboard.py::test_charts_never_produce_nan` was RED on `prerelease`
tip `d10c6ce`, inherited from that commit: the dashboard renders the tip commit
*subject* into a KPI card (`make_dashboard.py:922`), and the subject is
"stop the dashboard **NaN** guard from flagging ordinary prose". The prose
stripper covered `title=` attributes and the `reason` column but not that KPI, so
the fix commit left every later cycle's pytest precondition red. The stripper now
also removes the prerelease KPI, which is git prose like the reason column.

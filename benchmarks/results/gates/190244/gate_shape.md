# 190244 gate shape — why no gate was run

Single variable: **how the `min_tokens` character floor is derived from the
isolated prefix decode**. No kernel, model graph, scheduler policy, sampler or
tokenizer binding touched.

This cycle repairs a defect that cycle 184940 (`6300046`) introduced. It is a
behavioural regression in shipped code, so it outranks the perf lanes.

## The defect

184940 made `min_tokens` gate *string* stops by pushing a floor into the search:

    _first_stop(self._text, self._floor(self._text, token_ids))

`_floor` cached, once per request,

    self._floor_cache = len(self.decode(token_ids[: self.min_tokens]).rstrip("\ufffd"))

Two independent errors hide in that one line, and the second is why a
"compute the common prefix once" patch would not have been enough:

1. **`prefix` is decoded in isolation, but the search runs on `_text`.** `_text`
   is accumulated from context windows (`_decode_pending`). A tokenizer that
   rewrites text at the boundary — HF's `clean_up_tokenization_spaces` turns
   `" ."` into `"."` — makes the isolated decode *longer* than the same span
   inside the real text. `len(prefix)` then points past a stop string that a
   token *after* the window produced, and `text.find(s, floor)` never sees it.

2. **The offset must be recomputed as `_text` grows, but it was cached as an
   `int`.** The divergence only becomes visible on the step where the rewriting
   token arrives, which is exactly the step at which `len(token_ids)` first
   reaches `min_tokens` — the same step the cache is filled. So even a
   common-prefix computation frozen at that moment keeps the stale, too-long
   value.

Concrete trigger on the repo's own `_CleanupTokenizer`
(`tests/test_detokenizer_rewrite_resync.py`, `" ."` → `"."`), `min_tokens=3`,
`stop=["."]`, tokens `["hello"][" world"][" "]["."]`:

    decode(ids[:3]) = "hello world "   -> len == 12   (floor lands here)
    _text           = "hello world."   -> the "." is at index 11
    text.find(".", 12) == -1

Measured before the fix: `finished_by_stop=False`, `emitted="hello world."` — the
request runs to `max_tokens` and reports `finish_reason="length"`, with the stop
marker leaked into the client's text. Cycle 184940's tree had honoured that stop,
so this is a regression against the contract `test_detokenizer_rewrite_resync.py`
exists to guarantee.

Severity note: for the shipped Qwen3 tokenizer `clean_up_tokenization_spaces` is
false (ledger 160003/163001), so this class is synthetic *for this model*. It is
not synthetic for the API surface, which accepts any tokenizer and any
`skip_special_tokens`/stop combination.

## The fix

`_floor` now caches the **decoded prefix string**, not an offset, and derives the
offset on every call as the longest common prefix of that string and `_text`:

    self._floor_prefix = self.decode(token_ids[: self.min_tokens]).rstrip("\ufffd")
    limit = min(len(self._floor_prefix), len(text))
    floor = 0
    while floor < limit and self._floor_prefix[floor] == text[floor]:
        floor += 1
    return floor

On a prefix-stable tokenizer `_floor_prefix` is a prefix of `text`, so the common
prefix length equals `len(prefix)` — **byte-identical to 184940 on the whole
existing suite**, which is what `test_prefix_stable_tokenizer_keeps_protecting_the_window`
pins explicitly.

Cost: one `decode` of `min_tokens` ids per request (unchanged) plus a
`min(len(prefix), len(text))` character comparison per step, only when
`stop` is non-empty and the window has been reached. `min_tokens <= 0` returns 0
before any of it — the gate and accuracy paths never touch it.

## Gate shape

`perf_index` is 1.0000 **by construction**, not by measurement:

* `benchmarks/bench_gate.py:143-168` times raw `engine.add_request` / `engine.step`;
  the only `generate()` calls are the untimed `warm()` (`:325`) and `serve`
  (`:273-296`), and both pass `min_tokens=0` with no stop strings.
* `benchmarks/bench_gate.py:66,219` constructs `LLMEngine` only — no
  `IncrementalDetokenizer` in any timed region.
* `benchmarks/check_accuracy.py:103,125-129` builds `LLMEngine` and calls
  `generate(SamplingParams(temperature=0.0, max_tokens=..., ignore_eos=True))`
  with no stop and `min_tokens=0`.
* `scripts/run_gate.py` does not import `mini_vllm`.
* The only other construction site of the async facade is
  `mini_vllm/server/cli.py:87` (HTTP server), outside the harness.

The accuracy check was nonetheless re-run on this tree as an end-to-end proof that
the `min_tokens=0` path is untouched: **12/12 exact, token_agreement 1.0000**
(`accuracy.json`).

Gate command, had a perf lever been available (recorded for completeness):

    python scripts/run_gate.py --baseline-ref prerelease --candidate-repo . \
      --model /data/home/lucasbai/models/Qwen3-0.6B --reps 1 --rounds 4 \
      --accuracy --out /tmp/gate_190244

Not run: a gate cannot measure this change, and the host was at loadavg 2.06 with
no perf variable under construction. No gate time was burned.

## Bite

Reverting only the floor computation —

    return min(len(self._floor_prefix), len(text))

— gives **2 failed, 7 passed** on
`tests/test_detokenizer_min_tokens_stop_string.py`:

    FAILED test_isolated_prefix_decode_must_not_hide_a_later_stop
    FAILED test_isolated_prefix_decode_must_not_hide_a_later_stop_at_finalize

With the fix: 13 passed in that file; **468 passed** for the whole suite
(465 before + 3 new).

## Lane outcome

`attn-190244`, `lin-190244` and `perfb1-190244` all refuted with arithmetic
(ceilings 1.0267 / 1.0244-1.0283 / 1.0191, every one below the 1.03 bar), so
there was no perf variable to gate. The four remaining lane proposals
(`docs-190244` 12 citation corrections, `mem-190244` test-only mirror-clamp pin,
`corr-190244` per-request `seed` contract, `mth-190244` host-envelope provenance)
are queued for later cycles.

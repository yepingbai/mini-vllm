# 184940 gate shape — why no gate was run

Single variable: **whether `min_tokens` also protects a request from a *string*
stop**. No kernel, model graph, scheduler policy or sampler touched.

## The defect

`min_tokens` was enforced on both token-id paths:

* `Scheduler._finish_reason` (`scheduler.py:152-157`) refuses to end a request
  while `num_completion_tokens < params.min_tokens`;
* `ModelRunner.prepare_bans` (`model_runner.py:551-566`) keeps eos / stop ids out
  of the draw inside the same window, so the token never enters the completion.

The string-stop path had no such guard. Stops are matched on detokenized text in
`IncrementalDetokenizer` (`_first_stop` `:45-47` in the base, `update` / `finalize`),
and both engines let a match override the scheduler:

    llm_engine.py:174-178    if detokenizer.finished_by_stop and not output.finished:
                                 self.scheduler.abort(seq)      # <- ignores min_tokens
    async_engine.py:429-432  same

So `min_tokens=6, stop=["w64 "]` ended after **two** tokens with
`finish_reason="stop"` whenever the model emitted the string early — reproduced
end to end on the tiny model (`acc` style greedy run, see the bite below).

The detokenizer only ever sees `completion_token_ids` (`llm_engine.py:173,180`), never
the prompt, so a stop string that merely *occurs in the prompt* cannot trigger it;
the model has to emit it. That is what makes this a real `min_tokens` violation
rather than a theoretical one: any chat template or code fence that the model
starts reproducing in its first two tokens is exactly the case `min_tokens` exists
to prevent.

## What the change does

* `IncrementalDetokenizer.__init__` gains a trailing `min_tokens: int = 0` and
  stores it. Positional compatibility is preserved; every existing caller keeps
  the default.
* New `_floor(text, token_ids)` returns the **character offset** below which a
  string stop may not end the request:
  * `min_tokens <= 0` -> `0`, before any decode (the hot path is unchanged);
  * fewer than `min_tokens` tokens generated -> `len(text)`, i.e. the whole text is
    protected;
  * otherwise `len(decode(token_ids[:min_tokens]).rstrip("\ufffd"))`, computed once
    per request and clamped to `len(text)` (a held-back replacement char can make
    the isolated decode one char longer than `_text`; clamping errs toward
    stopping one character early rather than never stopping).
* `_first_stop(text, floor=0)` **searches from the floor** (`text.find(s, floor)`)
  instead of finding the earliest match anywhere and then rejecting it. That
  distinction is load-bearing: with a filter-the-minimum gate an early protected
  match shadows every later legal one and the request never stops at all. The
  standalone test `test_skipped_early_match_does_not_shadow_a_later_match` is the
  test that rejects the naive shape.
* `finalize()` applies the floor only when `len(token_ids) >= min_tokens`. A
  request that finished for another reason (length, `max_model_len`) can never
  satisfy the window, so it keeps the legacy truncation and the client still does
  not see text past the stop string.
* Both call sites pass the value: `llm_engine.py:149-155` and
  `async_engine.py:339-345`. The blocking (sync) engine needed it as much as the
  async one — the defect is not in the facade.
* `tests/test_detokenizer_min_tokens_stop_string.py`: 6 tests — the window is
  honoured; a skipped early match does not shadow a later one; `min_tokens=0` is
  byte-identical **and** costs no extra `tokenizer.decode` call (counting
  tokenizer); the floor strips a held-back U+FFFD; a length-limited finalize keeps
  the legacy truncation; and an end-to-end `LLMEngine.generate` case.
* docs: test counts 459 -> 465 (`README.md:252,284`, `docs/TEAM_PROTOCOL.md:220`).

## Gate-inertness proof (import graph, not a timing claim)

    benchmarks/bench_gate.py:143-168  run_case: times raw engine.add_request + engine.step
                                      (no detokenizer is ever constructed in a timed region)
    benchmarks/bench_gate.py:66,219   LLMEngine only
    benchmarks/check_accuracy.py:103  LLMEngine; generate() at :125-129 passes
                                      SamplingParams(temperature=0.0, ..., ignore_eos=True)
                                      -- no stop strings, min_tokens defaults to 0
    scripts/run_gate.py               does not import mini_vllm

The only other `generate()` calls in `bench_gate.py` are the untimed `warm()`
(`:325`) and `serve` (`:273-296`) paths, both with `min_tokens=0` and no stop
strings. `perf_index` is 1.0000 by construction, not by measurement.

Byte-identical at `min_tokens=0` is not merely argued, it is measured:
`benchmarks/check_accuracy.py --model …/Qwen3-0.6B` re-run on this tree gives
**12/12 exact, token_agreement 1.0000**, i.e. the same tokens the golden file
recorded before the change (that path does construct detokenizers, so it is the
strong evidence).

## Bite

    # 1. drop the floor from the update path
    index = self._first_stop(self._text, self._floor(self._text, token_ids))
    -> index = self._first_stop(self._text)
    python -m pytest -q tests/test_detokenizer_min_tokens_stop_string.py
    -> 3 failed, 3 passed
       FAILED test_stop_string_inside_min_tokens_window_is_ignored
       FAILED test_skipped_early_match_does_not_shadow_a_later_match
       FAILED test_engine_honours_min_tokens_against_a_string_stop
       AssertionError: a stop string ended the request after 2 tokens
                       despite min_tokens=6 (finish_reason='stop')

    # 2. the naive shape: earliest match, then reject it if below the floor
    index = self._first_stop(self._text)
    if index >= 0 and index < self._floor(...): index = -1
    -> 1 failed, 5 passed
       FAILED test_skipped_early_match_does_not_shadow_a_later_match

Full suite with the fix: **465 passed, 1 warning in 14.05 s**.

## Why this was the only construction this round

Eight lanes submitted; the TL approved exactly one. The other seven were
refutations, closed doors, or governance work that must travel as its own
proposal:

* `attn` — the "zero-copy mirror read" is **already the shipped code**
  (`attention.py:272-273`: `k = k_mirror[:batch, :max_len]` is a view, stride 160
  >= 144); the hole branch is unreachable on the gate (8 identical prompts enter
  and leave together, `mirror_rows` stays `None` for all 16 steps) and where a
  hole does open the `index_select` is 1.6-1.9x *slower* than paging. Attention
  forced to zero cost yields `perf_index <= 1.0267`.
* `lin` — head bytes exactly 622,329,856 per step; `W.sum` re-measured at
  67.3 GB/s (the wall); panels >= 8 sit *at* the wall, so the whole remaining head
  slack is 3.49 ms against 5.38 ms needed; hard ceiling index 1.0191. The only
  >= 1.03 lever is a bf16 head (6.41 ms measured, ~1.045) and it is barred by the
  golden token-exact rule — a threshold proposal, not a head lever.
* `perfb1` — a profiler census gives ~3000 top-level dispatches/step; the only
  >= 1000-dispatch family is the norm+rope prologue (6.86 ms). The best
  *bit-exact* ATen collapse (`F.rms_norm`, verified maxdiff 0.0) saves 1.45 ms
  = index 1.008, and going further needs exactly the hand-written fusion already
  measured net-negative.
* `sched` — no correctness bug found: a KV-content simulator over 275 configs
  (~40k steps) found no double free, refcount leak, partial-block caching, queued
  abort or `can_append` overrun, and the stale-preemption closure still holds
  (every live sequence's highest block has `ref_count == 1`).
* `mth` — governance: the A/A null (pooled-median sd 2.60 pp, b1 bias +2.23%)
  means a nominal 1.03 bar is really +2.51%; derating to 1.035 is its own cycle.
  Correction to the standing queue note: v007 is **1.03518 and still clears
  1.035**, so nothing is retroactively disqualified (only a bias-only bar of
  1.0376 would flip it).
* `mem` — **refuted its own brief**: the `rows <= max_num_seqs` clamp already
  exists at `model_runner.py:273` (`min(self.config.max_num_seqs, …)`), so the
  allocation is bounded and the 4,293,918,720 B / 2.29x figure is the *unclamped*
  division, reachable only at the config-default `max_num_seqs=512` with an
  explicit opt-in budget. Unusable bytes are 0 in every configuration, the
  allocator runs once at startup, and the decode loop only reads the mirror — so
  this is RSS-only and can never clear 1.03. Residue: a test-only pin of the
  currently untested clamp, queued.
* `docs` — 12 stale line citations across `docs/*.md` (four of them the same
  `run_gate.py:213-218` -> `:243-248`), each verified individually and asserted to
  occur exactly once, queued as its own text-only cycle.

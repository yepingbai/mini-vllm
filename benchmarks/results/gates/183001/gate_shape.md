# 183001 gate shape — why no gate was run

Single variable: **the async facade's request bookkeeping**. No kernel, no model
graph, no scheduler policy, no sampler was touched.

## The defect

`AsyncLLMEngine.generate()` claimed a `request_id` by plain assignment:

    self._requests[request_id] = state

Nothing rejects a second live request reusing an id. The new state replaces the
incumbent in the dict, but the incumbent's `Sequence` stays in the scheduler and
keeps decoding. `_process()` then resolves the sequence id it is stepping back
through `self._seq_to_request[seq_id]`, which still points at the **old** id — so
it now returns the *duplicate's* state, whose `detokenizer` is not the one that
seeded the sequence.

Two live consequences, one of them fatal to the whole engine:

1. `_process()` hit `assert detokenizer is not None` (base `async_engine.py:383`).
   An assert inside the worker thread is not a request error, it is a thread
   death: `_fail_pending()` runs, the incumbent's stream is never emitted a
   terminal chunk (it hangs forever), and the aborted sequence's KV block is
   never returned to the pool.
2. Whenever the interleaving happens to line up, `_process()` detokenizes the
   incumbent's tokens into the duplicate's output queue, i.e. one client reads
   another client's text under its own `request_id`. (Derived from the same
   `_seq_to_request` aliasing; the shipped tests pin the refusal, not the leak.)

Both are reachable from the HTTP server (`mini_vllm/server/api_server.py` builds
the id from the client's `request_id`), so the id is not even a trusted internal
value.

## What the change does

* `_claim(state)` (new, before `_fail`): `self._requests.setdefault(state.request_id,
  state)` — one C-level operation, so two racing `generate()` calls cannot both
  win. The loser sets `state.finished = True` **before** anything is enqueued and
  raises `ValueError("request_id ... is already in flight")`; it does not pop,
  because the slot belongs to the request already in flight. The id is reserved
  from claim until the worker drops the state after the terminal output, so
  reusing an id after completion still works.
* `_fail_with(state, seq, exc)` (new, before `_fail_pending`): retire exactly one
  request — mark finished, `engine.abort_request(seq_id)`, pop
  `_seq_to_request[seq_id]` and `_requests[request_id]`, emit `exc` + `_DONE`.
  Unlike `_fail` this does not need an engine-wide fatal error, so a bookkeeping
  bug is bounded to the one caller instead of stranding the batch.
* `_process()`: the `assert detokenizer is not None` becomes a `_fail_with(...)`
  call plus `continue`. Unreachable while `_claim` guarantees one live state per
  id, kept deliberately as the defence in depth that turns "worker thread dies"
  into "one request fails".
* `tests/test_async_engine.py`: +3 tests (17 total): the duplicate is refused and
  the survivor completes with its own text; the refused duplicate queues nothing
  and leaves the incumbent streaming; an id is reusable after the request
  completed. All use `temperature=0.0` (the sequence is random-initialised, so a
  stochastic sampler makes the text assertions flaky) and are bounded by
  `asyncio.wait_for(5.0)` so the failure mode is a clean `pytest.fail("the
  duplicate request_id was admitted instead of refused")` rather than a hang.
* docs: `README.md` + `docs/TEAM_PROTOCOL.md` test counts 456 → 459.

## Gate-inertness proof (import graph, not a timing claim)

    benchmarks/bench_gate.py:66     from mini_vllm import LLMEngine, SamplingParams
    benchmarks/bench_gate.py:219    return LLMEngine(...)          # build_engine()
    benchmarks/check_accuracy.py:51 from mini_vllm import LLMEngine, SamplingParams
    benchmarks/check_accuracy.py:103 engine = LLMEngine(...)
    scripts/run_gate.py             does not import mini_vllm (shells out to the two above)

    grep -rn AsyncLLMEngine mini_vllm/ benchmarks/ scripts/   (no __pycache__)
    -> async_engine.py:41 (definition), __init__.py:4,14 (re-export),
       server/cli.py:84,87 and server/api_server.py:25,130,154 (HTTP server only)

No changed line is reachable from a gate run: every timed case calls
`engine.add_request` + `engine.step()` on the **synchronous** `LLMEngine`, and
`AsyncLLMEngine` is constructed nowhere in `benchmarks/` or `scripts/`.
`perf_index` is 1.0000 by construction, not by measurement, and the model, KV
layout, scheduler and sampler are byte-identical to base.

## Bite

    # 1. revert only the claim call
    self._claim(state)  ->  self._requests[request_id] = state
    python -m pytest -q tests/test_async_engine.py
    -> 2 failed, 15 passed
       FAILED test_duplicate_live_request_id_is_refused_and_survivor_completes
       FAILED test_refused_duplicate_queues_nothing_and_keeps_the_incumbent_streaming
       Failed: the duplicate request_id was admitted instead of refused

    # 2. revert the whole module to base, keep the new tests
    git checkout HEAD -- mini_vllm/engine/async_engine.py
    -> 2 failed, 15 passed   (same two tests)

Standalone reproduction (`repro_duplicate_request_id.py` in this directory, run
under `pytest -s` so it can use the `tiny_model` fixture). It parks the worker on
its first `step()` so the incumbent is provably in flight, then starts the
duplicate:

    base 355a8ed            with this cycle's fix
    ----------------------  ----------------------------------
    fatal? True             fatal? False
    err= AssertionError()   err= None
    first  -> HUNG          first  -> 'w64 w65 w78 w14 w92 w36 w78 w5'
    second -> 'RuntimeError: engine is in a fatal state: '
                            second -> "ValueError: request_id 'dup' is already in flight"
    _seq_to_request == {1: 'dup'}   _seq_to_request == {}
    free blocks 64 -> 63            free blocks 64 -> 64

The leaked block in the base run is the aborted sequence's KV block that the
dead worker never returned; the aliased `_seq_to_request` entry is the mechanism
behind consequence (1) above.

Full suite with the fix: **459 passed, 1 warning in 13.95 s**
(`tests/test_async_engine.py` alone: 17 passed).

## Why this was the only construction this round

Eight lanes submitted; the TL approved exactly one. The other seven were
refutations, sub-bar ceilings, or governance work that must travel as its own
proposal:

* `perfb1` — prologue fusion (rope+norm) measured **slower**: +4.9/+16.9 µs per
  layer (variant A) and +10.9/+18.0 µs (variant B) over 80/200 reps ⇒ −0.47 to
  −0.50 ms per step; lane ceiling index 1.013–1.019 against a 5.23 ms target.
* `perfstep` — no padding exists to remove (eager batch == `n_seqs`; b1's
  `expand(2)` never fires because every Qwen3 out-dim is `%8 == 0`), metadata
  cost 0.0655 ms/step, b8 already one bmm per layer with optimal panels; ceiling
  1.0084.
* `lin` — the LM head reads 622.6 MB exactly once and is never copied or
  re-panelled; the whole layout lever spans 3.50 ms (index ≤ 1.0265) and the
  5.23 ms target needs 82.9 GB/s against 67.4 GB/s measured.
* `attn` — no attention change can reach the bar; prefers zero-copy KV mirror
  reads (queued).
* `samp`, `mem`, `docs` — real defects, but each is its own single variable and
  each is queued behind this one.
* `mth` — governance: the A/A calibration cell already proves the +2.2% b1
  offset is per-process rather than worktree-shaped, so derating the bar from
  1.03 to 1.035 (false-accept 9.38% → 5.72%) retroactively disqualifies v007 and
  needs its own cycle and sign-off.

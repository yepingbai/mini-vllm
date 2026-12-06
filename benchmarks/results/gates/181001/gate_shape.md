# 181001 gate shape — why no gate was run

Single variable: `AsyncLLMEngine.generate()` after `shutdown()` accepted work into a
queue whose only consumer had already left its loop, then awaited it with no timeout.

## Gate-inertness proof (import graph, not a timing claim)

    benchmarks/bench_gate.py:66   from mini_vllm import LLMEngine, SamplingParams
    benchmarks/bench_gate.py:219  return LLMEngine(...)

`AsyncLLMEngine` is constructed in exactly one place in the tree —
`mini_vllm/server/cli.py:87` — and consumed by `mini_vllm/server/api_server.py`.
`bench_gate.py` imports neither module, so no changed line is reachable from a gate
run: `perf_index` is 1.0000 by construction, not by measurement.

`mini_vllm/__init__.py:4,14` does re-export the class, so the module is *imported* by
the gate's `from mini_vllm import LLMEngine`; the change is inside
`AsyncLLMEngine.generate` / a new private method, i.e. never executed.

## What the change does

* new `_raise_if_closed()` = `_raise_if_fatal()` + `if self._shutdown.is_set(): raise RuntimeError("engine has been shut down")`
* called at the entry of `generate()`, and again immediately after
  `self._inbound.put(state)` (the enqueue race arm): mark the state finished, drop it
  from `_requests` under an identity check, raise before the `try:` so the `finally:`
  does not queue an abort nobody will drain
* `_fatal` deliberately not reused as the latch: `tests/test_async_engine.py`
  (`test_clean_shutdown_is_not_fatal`) pins that a clean stop is not a failure

## Bite

    git checkout -- mini_vllm/engine/async_engine.py && pytest tests/test_async_engine.py -q
    -> 2 failed, 12 passed   (both new tests fail with asyncio TimeoutError)
    restored -> 14 passed

Full suite with the fix: **449 passed in 11.26 s**.

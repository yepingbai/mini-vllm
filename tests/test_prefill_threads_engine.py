"""The wide prefill pool and its restore, asserted on the real engine.

``tests/test_prefill_threads.py`` pins ``_run_prefill`` against a fake model and
``ModelRunner.__new__``; that proves the wrapper's arithmetic but never touches
the call chain a real request takes (``LLMEngine.step`` -> ``ModelRunner.run``
-> ``run_model``).  Two properties of the accepted change therefore had no test
at all:

1. *Token identity.*  The frozen accuracy golden was produced with the
   configured thread count on every step; a 16-wide reduction tree is a
   different summation order, so "the default fp32 greedy path still produces
   the same tokens" is a real claim about this change, not a property of the
   wrapper.  The gate's 12 prompts check it once per cycle; this test checks it
   on an engine that is cheap enough to build in the suite.
2. *The restore, observed the way decode observes it.*  A decode forward that
   inherited the wide pool would lose ~14%, so what matters is the count each
   *forward* sees inside a real generate, not the count after the call returns.

The widening is driven through ``MINI_VLLM_PREFILL_THREADS`` rather than the
host-derived default, so the assertion is deterministic on any core count (a
2-core CI box derives the same count as configured and would make the test
vacuous).
"""

import os

import pytest
import torch

from mini_vllm import LLM, SamplingParams

ENGINE_KWARGS = dict(
    device="cpu",
    dtype="float32",
    max_model_len=128,
    max_num_seqs=4,
    max_num_batched_tokens=128,
    # Both engines below must agree, or ModelRunner.check_block_size_agrees
    # refuses to step (it exists to stop two engines from republishing the
    # process-global block size with different values).
    kvcache_block_size=4,
    num_kvcache_blocks=64,
    enforce_eager=True,
)


class _ForwardRecorder:
    """Delegates to the real decoder and records the pool width per forward."""

    def __init__(self, model):
        self._model = model
        self.counts = []

    def __call__(self, input_ids, positions):
        self.counts.append(torch.get_num_threads())
        return self._model(input_ids, positions)

    def compute_logits(self, hidden):
        return self._model.compute_logits(hidden)


def _generate(tiny_model, prompt_ids, configured, env):
    """Run one greedy generate; return (token_ids, pool width seen per forward)."""
    if env is None:
        os.environ.pop("MINI_VLLM_PREFILL_THREADS", None)
    else:
        os.environ["MINI_VLLM_PREFILL_THREADS"] = str(env)
    torch.set_num_threads(configured)
    llm = LLM(tiny_model, **ENGINE_KWARGS)
    recorder = _ForwardRecorder(llm.model_runner.model)
    llm.model_runner.model = recorder
    try:
        out = llm.generate(
            [prompt_ids],
            SamplingParams(max_tokens=8, temperature=0.0),
            use_tqdm=False,
        )[0]
        return list(out["token_ids"]), list(recorder.counts)
    finally:
        llm.exit()


@pytest.fixture
def thread_state(monkeypatch):
    """Restore both pieces of process-global state this test mutates."""
    original = torch.get_num_threads()
    monkeypatch.delenv("MINI_VLLM_PREFILL_THREADS", raising=False)
    try:
        yield
    finally:
        torch.set_num_threads(original)
        monkeypatch.delenv("MINI_VLLM_PREFILL_THREADS", raising=False)


def test_engine_widens_only_prefill_and_returns_identical_tokens(tiny_model, prompt_ids, thread_state):
    configured = 2
    wide = configured + 1

    # ``env=configured`` is the no-widening control: ``_run_prefill`` never
    # narrows the pool, so every forward runs at the configured count.  (Leaving
    # the variable unset would widen here too -- the derived default is
    # ``min(cpu_count // 2, 16)`` -- and the "control" would be the treatment.)
    baseline_tokens, baseline_counts = _generate(tiny_model, prompt_ids, configured, env=configured)
    assert set(baseline_counts) == {configured}, (
        "the control arm must run every forward, prefill included, at the configured count; "
        f"saw {baseline_counts}"
    )

    widened_tokens, widened_counts = _generate(tiny_model, prompt_ids, configured, env=wide)
    assert widened_counts, "the recorder saw no forward at all"
    assert widened_counts[0] == wide, (
        "the first (prefill) forward must run at the wide count, else the test proves nothing; "
        f"saw {widened_counts}"
    )
    assert set(widened_counts[1:]) == {configured}, (
        "every later (decode) forward must run at the configured count -- a leaked pool costs "
        f"decode ~14%; saw {widened_counts}"
    )
    assert torch.get_num_threads() == configured, "the wide count must not outlive generate()"

    assert widened_tokens == baseline_tokens, (
        "default fp32 greedy tokens must not depend on the prefill pool width "
        f"(widened {widened_tokens} != baseline {baseline_tokens})"
    )


def test_generate_leaves_the_configured_count_in_place(tiny_model, prompt_ids, thread_state):
    configured = 2
    _generate(tiny_model, prompt_ids, configured, env=configured + 1)
    assert torch.get_num_threads() == configured

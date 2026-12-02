"""Prefill runs at one thread per physical core; decode keeps the configured count.

The engine builds its intra-op pool once at startup with the ``--threads``
count, which is the decode count and stays the decode count.  Prefill is a
compute-bound GEMM phase that keeps scaling past it, so ``run_model`` widens
only around a prefill forward and restores in ``finally``.  These tests pin the
three properties that makes that safe: the count is derived (not a literal),
the wide count is used *only* on prefill steps, and the configured count is
always back in place afterwards -- including when the forward raises, because a
decode step that inherited the wide pool would lose ~14%.
"""

import os
import types

import pytest
import torch

from mini_vllm.engine.model_runner import ModelRunner
from mini_vllm.platform import prefill_threads


class _RecordingModel:
    """Stand-in for the decoder: records the thread count each forward sees."""

    def __init__(self, fail_on_call: int | None = None):
        self.counts: list[int] = []
        self.fail_on_call = fail_on_call

    def __call__(self, input_ids, positions):
        self.counts.append(torch.get_num_threads())
        if self.fail_on_call is not None and len(self.counts) == self.fail_on_call:
            raise RuntimeError("boom")
        return torch.zeros(input_ids.size(0), 4)

    def compute_logits(self, hidden):
        return hidden


def _runner(model) -> ModelRunner:
    # run_model's prefill path touches only ``enforce_eager`` and ``model``.
    runner = ModelRunner.__new__(ModelRunner)
    runner.enforce_eager = True
    runner.model = model
    return runner


#: A single sequence this long is the only shape that widens (see
#: ``ModelRunner.wide_prefill_applies``); 512 is the gate's prefill case.
_WIDE_TOKENS = 512


def _call(runner, is_prefill: bool, positions=None):
    positions = torch.arange(_WIDE_TOKENS) if positions is None else positions
    ids = torch.zeros(positions.numel(), dtype=torch.long)
    return ModelRunner.run_model(runner, ids, positions, is_prefill)


def _batched_short_prefill(seqs: int = 8, per_seq: int = 128) -> torch.Tensor:
    """What ``prepare_prefill`` emits for ``seqs`` prompts of ``per_seq`` tokens."""
    return torch.cat([torch.arange(per_seq) for _ in range(seqs)])


def test_prefill_thread_count_is_one_per_physical_core_plus_half(monkeypatch):
    """16c/32t is the gate host: 16 physical threads plus half a core of SMT.

    24 workers on that part measured 1.45x the M=512 GEMM of 16 workers
    (12.3 -> 8.1-8.5 ms), and the widen/restore around the forward is free.
    """
    monkeypatch.delenv("MINI_VLLM_PREFILL_THREADS", raising=False)
    monkeypatch.setattr("mini_vllm.platform.os.cpu_count", lambda: 32)
    assert prefill_threads() == 24, "16 physical + half a core of SMT"
    monkeypatch.setattr("mini_vllm.platform.os.cpu_count", lambda: 8)
    assert prefill_threads() == 4, "small hosts stay at one per physical core"
    monkeypatch.setattr("mini_vllm.platform.os.cpu_count", lambda: 64)
    assert prefill_threads() == 24, "capped at 24: 32 threads is a measured cliff"
    monkeypatch.setattr("mini_vllm.platform.os.cpu_count", lambda: 16)
    assert prefill_threads() == 12, "8 physical + half a core of SMT"


def test_prefill_thread_env_override_wins_and_is_validated(monkeypatch):
    monkeypatch.setenv("MINI_VLLM_PREFILL_THREADS", "12")
    assert prefill_threads() == 12
    monkeypatch.setenv("MINI_VLLM_PREFILL_THREADS", "0")
    assert prefill_threads() == 1, "a zero/negative override must clamp to one thread, not crash"
    monkeypatch.setenv("MINI_VLLM_PREFILL_THREADS", "many")
    with pytest.raises(ValueError, match="MINI_VLLM_PREFILL_THREADS"):
        prefill_threads()
    monkeypatch.delenv("MINI_VLLM_PREFILL_THREADS")
    assert prefill_threads() > 0


def test_prefill_uses_the_wide_pool_and_decode_does_not(monkeypatch):
    configured = torch.get_num_threads()
    monkeypatch.setenv("MINI_VLLM_PREFILL_THREADS", str(configured + 1))
    model = _RecordingModel()
    runner = _runner(model)

    _call(runner, True)
    assert model.counts == [configured + 1], "prefill must run at the wide count"
    assert torch.get_num_threads() == configured, "the wide count must not outlive the step"

    _call(runner, False)
    assert model.counts[1] == configured, "decode must run at the configured count"
    assert torch.get_num_threads() == configured


def test_the_configured_count_survives_a_failing_forward(monkeypatch):
    configured = torch.get_num_threads()
    monkeypatch.setenv("MINI_VLLM_PREFILL_THREADS", str(configured + 1))
    runner = _runner(_RecordingModel(fail_on_call=1))

    with pytest.raises(RuntimeError, match="boom"):
        _call(runner, True)
    assert torch.get_num_threads() == configured, (
        "an exception in prefill must not leave the process at the wide decode-hurting count"
    )


def test_only_a_long_single_sequence_widens(monkeypatch):
    """The scope guard: a batched short prefill must take the baseline path.

    Widening costs the *following* decode steps ~2.5% whatever the width
    (decode_b8 0.9747 at 20 threads, 0.9709 at 24), so the wide pool is only
    worth having on a prefill long enough to dominate the run.
    """
    configured = torch.get_num_threads()
    monkeypatch.setenv("MINI_VLLM_PREFILL_THREADS", str(configured + 1))

    batched = _RecordingModel()
    _call(_runner(batched), True, positions=_batched_short_prefill())
    assert batched.counts == [configured], "8 x 128 must not widen"

    short = _RecordingModel()
    _call(_runner(short), True, positions=torch.arange(128))
    assert short.counts == [configured], "128 tokens is below the widen floor"

    long = _RecordingModel()
    _call(_runner(long), True, positions=torch.arange(512))
    assert long.counts == [configured + 1], "one 512-token sequence does widen"
    assert torch.get_num_threads() == configured


def test_a_batched_prefill_keeps_the_shipped_thread_count(monkeypatch):
    """The fallback is the shipped 16-worker prefill -- never the decode count.

    Confining the SMT width to a long single prompt is what keeps decode_b8 at
    1.0076 instead of 0.9709.  But the confinement must hand those prefills back
    to the count they always ran at, not to the decode count: the 8 x 128 prefill
    that opens a decode_b8 run went 2397 -> 2969 ms to first token (+24%) when
    the guard dropped it to 8 threads, and no gate case scores that.  It is also
    why ``MINI_VLLM_PREFILL_THREADS`` overrides the wide count only.
    """
    configured = torch.get_num_threads()
    monkeypatch.setenv("MINI_VLLM_PREFILL_THREADS", str(configured + 1))
    physical = (os.cpu_count() or 8) // 2
    narrow = max(1, min(16, physical))

    assert prefill_threads(wide=False) == narrow, "the env override is the wide count only"
    assert prefill_threads() == configured + 1, "the wide count still honours the override"

    model = _RecordingModel()
    _call(_runner(model), True, positions=_batched_short_prefill())
    assert model.counts == [max(configured, narrow)], (
        "a batched prefill runs at the shipped prefill count, widened over the decode "
        "count only if that count is genuinely larger"
    )
    assert torch.get_num_threads() == configured


def test_wide_prefill_predicate():
    applies = ModelRunner.wide_prefill_applies
    assert applies(torch.arange(512)) is True
    assert applies(torch.arange(100, 400)) is True, "a cached-prefix offset is still one sequence"
    assert applies(torch.arange(128)) is False, "below the 256-token floor"
    assert applies(_batched_short_prefill()) is False, "positions restart at each sequence"
    assert applies(_batched_short_prefill(2, 256)) is False, "length alone is not the test"
    assert applies(torch.arange(1024)) is True


def test_a_narrower_override_is_a_no_op(monkeypatch):
    configured = torch.get_num_threads()
    monkeypatch.setenv("MINI_VLLM_PREFILL_THREADS", str(max(1, configured - 1)))
    model = _RecordingModel()
    _call(_runner(model), True)
    assert model.counts == [configured], "the pool is never narrowed on a prefill step"
    assert torch.get_num_threads() == configured

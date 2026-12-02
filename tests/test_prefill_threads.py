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


def _call(runner, is_prefill: bool):
    ids = torch.zeros(4, dtype=torch.long)
    positions = torch.arange(4)
    return ModelRunner.run_model(runner, ids, positions, is_prefill)


def test_prefill_thread_count_is_one_per_physical_core(monkeypatch):
    monkeypatch.delenv("MINI_VLLM_PREFILL_THREADS", raising=False)
    monkeypatch.setattr("mini_vllm.platform.os.cpu_count", lambda: 32)
    assert prefill_threads() == 16, "32 logical = 16 physical cores on the gate host"
    monkeypatch.setattr("mini_vllm.platform.os.cpu_count", lambda: 8)
    assert prefill_threads() == 4, "never wider than half the logical CPUs"
    monkeypatch.setattr("mini_vllm.platform.os.cpu_count", lambda: 64)
    assert prefill_threads() == 16, "capped at 16 so the pool cannot sprawl"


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


def test_a_narrower_override_is_a_no_op(monkeypatch):
    configured = torch.get_num_threads()
    monkeypatch.setenv("MINI_VLLM_PREFILL_THREADS", str(max(1, configured - 1)))
    model = _RecordingModel()
    _call(_runner(model), True)
    assert model.counts == [configured], "the pool is never narrowed on a prefill step"
    assert torch.get_num_threads() == configured

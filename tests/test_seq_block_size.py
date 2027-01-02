"""Regression: a spawned TP worker must publish its KV block size to Sequence.

``Sequence.block_size`` is process-global class state. In-process, ``LLMEngine``
sets it before constructing any runner. A ``tensor_parallel_size > 1`` worker is
spawned with ``spawn`` (fresh interpreter, no inherited class state), so
``ModelRunner.__init__`` must publish ``config.kvcache_block_size`` itself before
warmup builds a ``Sequence``. Otherwise ``Sequence`` keeps the module default
256 while ``prepare_decode`` uses the runner's block size, and the decode slot
points into another block's slots (silent KV corruption, not a crash).

These tests are model-free: they stub checkpoint construction/warmup/allocation
and exercise the real ``ModelRunner.__init__`` bookkeeping, real ``Sequence``
geometry and the real ``prepare_decode`` slot math.
"""

import sys
import types

import pytest
import torch

import mini_vllm.engine.model_runner as mr_mod
from mini_vllm.engine.model_runner import ModelRunner
from mini_vllm.engine.sequence import Sequence
from mini_vllm.utils.context import get_context

MODULE_DEFAULT_BLOCK_SIZE = 256


class _DummyModel:
    def __init__(self, *args, **kwargs):
        pass

    def eval(self):
        return self


def _stub_config(block_size: int):
    # A stand-in for Config: constructing the real one requires a checkpoint
    # directory, and none of its validation is under test here.
    return types.SimpleNamespace(
        model="stub",
        hf_config=types.SimpleNamespace(),
        kvcache_block_size=block_size,
        device="cpu",
        enforce_eager=True,
        tensor_parallel_size=1,
        dtype=torch.float32,
        max_num_batched_tokens=64,
        max_model_len=256,
        num_kvcache_blocks=64,
        # Config.vocab_size reads hf_config.vocab_size (config.py:164-165); the
        # runner samples inside it, so a stand-in without it cannot model Config.
        # 151936 is the Qwen3-0.6B table width and is inert in these tests.
        vocab_size=151936,
    )


@pytest.fixture(autouse=True)
def _restore_sequence_state(monkeypatch):
    """Keep this module's global class state from leaking into other tests."""
    monkeypatch.delenv("MINI_VLLM_ATTN", raising=False)
    original = Sequence.block_size
    try:
        yield
    finally:
        Sequence.set_block_size(original)


def _build_runner(monkeypatch, block_size: int, *, preset: int | None = None):
    """Build a real ModelRunner with model load/warmup/alloc stubbed out.

    ``preset`` mimics ``LLMEngine.__init__`` calling ``set_block_size`` in the
    same process. ``None`` mimics a spawned worker: a fresh interpreter where
    the class attribute is the module default.
    """
    Sequence.set_block_size(MODULE_DEFAULT_BLOCK_SIZE if preset is None else preset)
    observed = {}

    def fake_warmup(self):
        # The real warmup_model is the first place a Sequence is constructed.
        observed["block_size_at_warmup"] = Sequence.block_size

    monkeypatch.setattr(mr_mod, "get_model_class", lambda hf_config: _DummyModel)
    monkeypatch.setattr(mr_mod, "load_model", lambda model, path: None)
    monkeypatch.setattr(ModelRunner, "warmup_model", fake_warmup)
    monkeypatch.setattr(ModelRunner, "allocate_kv_cache", lambda self: None)
    runner = ModelRunner(_stub_config(block_size), 0, None)
    return runner, observed


def _decode_slot(runner: ModelRunner, num_tokens: int, block_table: list[int]) -> int:
    seq = Sequence([7] * num_tokens)
    seq.is_prefill = False
    seq.block_table = list(block_table)
    runner.prepare_decode([seq])
    return int(get_context().slot_mapping[0])


def test_spawned_worker_publishes_block_size_before_warmup(monkeypatch):
    runner, observed = _build_runner(monkeypatch, block_size=4)

    assert observed["block_size_at_warmup"] == 4, (
        "ModelRunner.__init__ built warmup Sequences while Sequence.block_size "
        "was still the module default; the fix must run before warmup"
    )
    assert Sequence.block_size == 4
    assert runner.block_size == 4


def test_spawned_worker_decode_slot_matches_configured_block_size(monkeypatch):
    runner, _ = _build_runner(monkeypatch, block_size=4)

    # 9 tokens at 4 tokens/block => 3 blocks; block 2 holds token 9 alone.
    slot = _decode_slot(runner, num_tokens=9, block_table=[0, 1, 2])

    assert Sequence.block_size == 4
    assert slot == 2 * 4 + 1 - 1  # 8; with the stale 256 default this is 16
    assert slot == 8


def test_in_process_preset_is_idempotent(monkeypatch):
    # LLMEngine already sets the same value before constructing the runner.
    runner, observed = _build_runner(monkeypatch, block_size=4, preset=4)

    assert observed["block_size_at_warmup"] == 4
    assert Sequence.block_size == 4
    assert _decode_slot(runner, num_tokens=9, block_table=[0, 1, 2]) == 8


def test_default_block_size_behavior_is_unchanged(monkeypatch):
    # The default (256) is what every single-device run uses: republishing the
    # same value must be a no-op for Sequence geometry and decode slots.
    runner, observed = _build_runner(monkeypatch, block_size=MODULE_DEFAULT_BLOCK_SIZE)

    assert observed["block_size_at_warmup"] == MODULE_DEFAULT_BLOCK_SIZE
    assert Sequence.block_size == MODULE_DEFAULT_BLOCK_SIZE

    # 300 tokens at 256 => 2 blocks, last block holds 44 tokens; slot 43.
    assert _decode_slot(runner, num_tokens=300, block_table=[0]) == 43


def test_second_engine_with_a_different_block_size_fails_loudly(monkeypatch):
    """Cross-engine poisoning must raise, not return plausible wrong tokens.

    ``Sequence.set_block_size`` is process-global, so a second engine built with
    a different ``kvcache_block_size`` overwrites it for everybody.  A runner
    whose own block size no longer matches would then compute decode slots from
    the wrong geometry and emit wrong tokens silently; the guard makes it loud.
    """
    runner, _ = _build_runner(monkeypatch, block_size=8)

    Sequence.set_block_size(8)
    runner.check_block_size_agrees()  # the healthy case is silent

    Sequence.set_block_size(4)  # a second engine republishes the global
    with pytest.raises(RuntimeError) as excinfo:
        runner.run([], is_prefill=False)

    message = str(excinfo.value)
    assert "Sequence.block_size is 4" in message
    assert "kvcache_block_size 8" in message
    assert "second engine" in message


def test_block_size_guard_does_not_fire_on_a_normal_engine(monkeypatch):
    # warmup_model() itself calls run(), so the guard has to be satisfied during
    # construction -- a false positive here would break every engine.
    runner, observed = _build_runner(monkeypatch, block_size=32)

    assert observed["block_size_at_warmup"] == 32
    runner.check_block_size_agrees()
    assert Sequence.block_size == 32

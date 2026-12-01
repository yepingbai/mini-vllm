"""An explicit positive ``num_kvcache_blocks`` must be bounded, not just floored.

``Config.__post_init__`` rejected only counts too small to hold one sequence, and
``ModelRunner.allocate_kv_cache`` sizes the pool itself only when the count is
``<= 0``.  A positive count therefore reached ``torch.empty`` unclamped: on this
host ``num_kvcache_blocks=10_000_000`` constructed cleanly and promised 152.6 GiB
against 45.0 GiB of reported free memory, then died inside the allocator with a
message that named no config field and no affordable count.

The bound must use the same budget expression the auto-sizer uses
(``min(0.5, gpu_memory_utilization)`` of available memory) and the same block
geometry, or the guard can admit a pool the engine then refuses to allocate.
"""

import pytest

from mini_vllm.config import Config, kv_block_bytes

GIB = 2**30
BLOCK_BYTES = 16384  # 2 * 2 layers * 32 tokens * 2 kv heads * 16 head_dim * 4 B
TINY_MAX_LEN = 256
TINY_BLOCK_SIZE = 32


@pytest.fixture()
def tiny(tiny_model):
    return tiny_model


def make_config(tiny, **overrides):
    values = dict(
        max_model_len=TINY_MAX_LEN,
        kvcache_block_size=TINY_BLOCK_SIZE,
        num_kvcache_blocks=8,
        device="cpu",
        dtype="float32",
        enforce_eager=True,
    )
    values.update(overrides)
    return Config(tiny, **values)


def patch_available(monkeypatch, value):
    """Replace the module-level probe Config calls; a huge value is unreachable."""
    monkeypatch.setattr(
        "mini_vllm.config.available_memory_bytes", lambda device=None: value
    )


def test_block_bytes_match_the_allocator_geometry(tiny):
    config = make_config(tiny)
    assert kv_block_bytes(
        config.hf_config, block_size=TINY_BLOCK_SIZE, dtype=config.dtype
    ) == BLOCK_BYTES
    assert BLOCK_BYTES == 512 * TINY_BLOCK_SIZE

    # One formula, not two: the runner must not carry a second copy that can
    # drift away from the number the Config-time bound was computed with.
    from mini_vllm.engine.model_runner import ModelRunner

    runner = ModelRunner.__new__(ModelRunner)
    runner.hf_config = config.hf_config
    runner.block_size = TINY_BLOCK_SIZE
    runner.config = config
    runner.world_size = 1
    assert runner._kv_block_bytes() == BLOCK_BYTES


def test_explicit_count_above_budget_is_refused(tiny, monkeypatch):
    patch_available(monkeypatch, GIB)
    with pytest.raises(ValueError) as excinfo:
        make_config(tiny, num_kvcache_blocks=10_000_000)
    message = str(excinfo.value)
    assert "152.6 GiB" in message
    assert "0.5 GiB" in message
    assert "estimated" in message


def test_budget_is_half_of_available_like_the_auto_sizer(tiny, monkeypatch):
    patch_available(monkeypatch, GIB)
    with pytest.raises(ValueError) as excinfo:
        make_config(tiny, num_kvcache_blocks=10_000_000)
    assert "num_kvcache_blocks <= 32768" in str(excinfo.value)

    # min(0.5, util): a tighter utilization must tighten the bound too.
    budget = int(GIB * 0.3)
    affordable = budget // BLOCK_BYTES
    assert affordable == 19660
    patch_available(monkeypatch, GIB)
    assert (
        make_config(
            tiny, num_kvcache_blocks=affordable, gpu_memory_utilization=0.3
        ).num_kvcache_blocks
        == affordable
    )
    with pytest.raises(ValueError):
        make_config(
            tiny, num_kvcache_blocks=affordable + 1, gpu_memory_utilization=0.3
        )


def test_message_admits_the_estimate_predates_the_weights(tiny, monkeypatch):
    patch_available(monkeypatch, GIB)
    with pytest.raises(ValueError) as excinfo:
        make_config(tiny, num_kvcache_blocks=10_000_000)
    message = str(excinfo.value)
    assert "before the model weights" in message
    assert "the real limit is lower" in message
    assert "-1" in message
    # The check runs before the weights exist, so it cannot promise safety.
    assert "safe" not in message


def test_a_pool_that_exactly_fits_the_budget_is_accepted(tiny, monkeypatch):
    patch_available(monkeypatch, 16 * BLOCK_BYTES)  # budget = 8 blocks
    assert make_config(tiny, num_kvcache_blocks=8).num_kvcache_blocks == 8
    with pytest.raises(ValueError):
        make_config(tiny, num_kvcache_blocks=9)


@pytest.mark.parametrize("sentinel", [-1, 0])
def test_auto_size_sentinels_never_probe_or_refuse(tiny, monkeypatch, sentinel):
    def boom(device=None):
        raise AssertionError("the auto-size sentinels must not probe memory")

    monkeypatch.setattr("mini_vllm.config.available_memory_bytes", boom)
    assert make_config(tiny, num_kvcache_blocks=sentinel).num_kvcache_blocks == sentinel


def test_guard_runs_after_dtype_resolution(tiny, monkeypatch):
    """A dtype error must win; reaching the bound proves dtype was resolved."""
    patch_available(monkeypatch, 0)
    with pytest.raises(ValueError) as excinfo:
        make_config(tiny, dtype="auto", num_kvcache_blocks=1024)
    assert "num_kvcache_blocks" in str(excinfo.value)
    assert "dtype" not in str(excinfo.value).lower()

"""The CPU KV auto-sizer must charge the dense mirror to the same budget.

On CPU ``ModelRunner.__init__`` forces ``enforce_eager``, so ``allocate_kv_mirror``
always runs and reserves up to ``MIRROR_BUDGET_MB_DEFAULT`` (300 MiB) immediately
after ``allocate_kv_cache``.  Only the paged pool was charged, so inside a tight
``MemoryMax=`` scope the two siblings were sized past the limit and the job was
OOM-killed instead of failing fast.

``tests/test_kv_mirror_budget.py`` pins the mirror's own arithmetic at the b8
cliff; this file pins the *sum*.
"""

import torch

MB = 2**20


def _runner(available, max_model_len=512, max_num_seqs=64, layers=8, kv_heads=4,
            head_dim=128, block_size=64, util=0.9):
    from types import SimpleNamespace

    from mini_vllm.engine.model_runner import ModelRunner

    runner = ModelRunner.__new__(ModelRunner)
    runner.world_size = 1
    runner.device = "cpu"
    runner.block_size = block_size
    runner.enforce_eager = True  # what __init__ does when the device is not CUDA
    runner.config = SimpleNamespace(
        num_kvcache_blocks=-1, max_model_len=max_model_len, dtype=torch.float32,
        gpu_memory_utilization=util, max_num_seqs=max_num_seqs,
    )
    runner.hf_config = SimpleNamespace(
        num_hidden_layers=layers, num_key_value_heads=kv_heads,
        num_attention_heads=kv_heads, hidden_size=kv_heads * head_dim,
    )
    runner.model = SimpleNamespace(modules=lambda: [])
    return runner


def _reserved_mb(runner):
    kv = runner.kv_cache.numel() * runner.kv_cache.element_size()
    mirror = getattr(runner, "kv_mirror", None)
    mir = 0 if mirror is None else mirror.numel() * mirror.element_size()
    return kv / MB, mir / MB


def test_kv_pool_plus_mirror_stays_inside_the_cpu_budget(monkeypatch):
    import mini_vllm.engine.model_runner as model_runner

    available = 4096 * MB
    monkeypatch.setattr(model_runner, "available_memory_bytes", lambda: available)
    runner = _runner(available)
    runner.allocate_kv_cache()
    runner.allocate_kv_mirror(4, 128)

    kv_mb, mirror_mb = _reserved_mb(runner)
    budget_mb = available * min(0.5, runner.config.gpu_memory_utilization) / MB
    assert mirror_mb > 100, f"the mirror must be live here, got {mirror_mb} MiB"
    assert kv_mb + mirror_mb <= budget_mb, (
        f"KV pool {kv_mb:.1f} MiB + mirror {mirror_mb:.1f} MiB exceeds the "
        f"{budget_mb:.1f} MiB budget by {kv_mb + mirror_mb - budget_mb:.1f} MiB"
    )


def test_tight_scope_is_never_sized_past_its_limit(monkeypatch):
    """512 MiB headroom: before the fix the sizer reserved 256 + 300 = 556 MiB.

    Either the pool shrinks or the engine fails fast naming the knob; silently
    over-reserving a cgroup limit is the bug.
    """
    import mini_vllm.engine.model_runner as model_runner

    limit = 512 * MB
    monkeypatch.setattr(model_runner, "available_memory_bytes", lambda: limit)
    runner = _runner(limit)
    try:
        runner.allocate_kv_cache()
    except RuntimeError as exc:  # fail fast, and name the knob
        assert "gpu_memory_utilization" in str(exc)
        return
    runner.allocate_kv_mirror(4, 128)
    kv_mb, mirror_mb = _reserved_mb(runner)
    assert (kv_mb + mirror_mb) * MB <= limit, (
        f"reserved {kv_mb + mirror_mb:.1f} MiB inside a {limit / MB:.0f} MiB scope"
    )


def test_when_the_budget_binds_the_mirror_is_still_charged(monkeypatch):
    """A long-context batch makes the memory budget, not worst_case, the binder.

    Before the fix the pool alone was squeezed into the budget and the 300 MiB
    mirror was then handed out on top of it.
    """
    import mini_vllm.engine.model_runner as model_runner

    available = 1024 * MB
    monkeypatch.setattr(model_runner, "available_memory_bytes", lambda: available)
    runner = _runner(available, max_model_len=4096, max_num_seqs=32, block_size=64)
    runner.allocate_kv_cache()

    kv_mb, mirror_mb = _reserved_mb(runner)
    budget_mb = available * min(0.5, runner.config.gpu_memory_utilization) / MB
    assert mirror_mb > 100, f"the mirror must be live here, got {mirror_mb} MiB"
    assert kv_mb + mirror_mb <= budget_mb, (
        f"KV pool {kv_mb:.1f} MiB + mirror {mirror_mb:.1f} MiB exceeds the "
        f"{budget_mb:.1f} MiB budget by {kv_mb + mirror_mb - budget_mb:.1f} MiB"
    )

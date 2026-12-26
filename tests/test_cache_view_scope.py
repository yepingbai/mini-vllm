"""Pin the *scope* of ``_cache_view``: which branch calls it, and when it hits.

Cycle 012114.  A measured hit rate was published twice with the wrong subject:
first as ``decode_b1``'s rate (000158 §7.384 text), then as "b8's layer-step
count" (000158's rewrite).  The conclusion -- that the closed-door rows are
scoped rather than retracted -- survives both, but the mechanism was wrong, so
it is worth a test rather than another paragraph.

Two code facts carry the correction, and both are testable:

* the paged-cache fast path is called from exactly one place, inside the
  ``batch == 1`` branch of ``_naive_decode``, so a b8 step can never produce a
  hit count at all (a b8 step is 0 calls, not "0 hits");
* a hit is a property of the *block table*, not of the batch size: a contiguous
  ascending run is a view, -1 padding / a gap / a reused-prefix table is not.

The end-to-end numbers (b1 prefix-off 2100/2100 across five sequential
requests; b1 prefix-on 420/2100 with 476 gathers per run) come from a real
0.6B probe recorded next to this cycle's ledger, in
``benchmarks/results/gates/012114/cache_view_scope_probe.json``.  A tiny random
model cannot reproduce them: its block reuse happens to stay contiguous, which
is exactly the measurement error this file exists to prevent.
"""

import ast
import inspect

import torch

from mini_vllm.layers import attention
from mini_vllm.sampling_params import SamplingParams
from tests.test_engine_e2e import build_llm


def _counting_cache_view(monkeypatch):
    """Count calls/hits/misses without changing what ``_cache_view`` returns."""
    calls = {"n": 0, "hits": 0, "misses": 0}
    real = attention._cache_view

    def wrapper(k_cache, v_cache, block_ids, length):
        out = real(k_cache, v_cache, block_ids, length)
        calls["n"] += 1
        calls["hits" if out is not None else "misses"] += 1
        return out

    monkeypatch.setattr(attention, "_cache_view", wrapper)
    return calls


def test_cache_view_has_one_call_site_inside_the_single_sequence_branch():
    """b8 cannot hit it: the only call lives under ``if batch == 1``."""
    tree = ast.parse(inspect.getsource(attention))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_cache_view"
    ]
    assert len(calls) == 1, f"expected exactly one _cache_view call, found {len(calls)}"

    decode = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "_naive_decode"
    )
    guarded = [
        node
        for node in ast.walk(decode)
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and ast.unparse(node.test) == "batch == 1"
    ]
    assert len(guarded) == 1
    body_calls = [
        node
        for node in ast.walk(guarded[0])
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_cache_view"
    ]
    assert len(body_calls) == 1, "the call site must sit inside `if batch == 1`"
    # The fallback that produces the copy path must be in the same branch.
    assert any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_gather_cached"
        for node in ast.walk(guarded[0])
    )


def test_cache_view_only_accepts_a_contiguous_ascending_block_run():
    """The gate's hit rate is a block-table property, so pin the predicate."""
    block_size, num_blocks, heads, dim = 4, 8, 2, 3
    k = torch.arange(num_blocks * block_size * heads * dim, dtype=torch.float32).reshape(
        num_blocks, block_size, heads, dim
    )
    v = k + 1000.0

    k_view, v_view = attention._cache_view(k, v, [0, 1, 2], 10)
    assert torch.equal(k_view, k.view(-1, heads, dim)[:10])
    assert torch.equal(v_view, v.view(-1, heads, dim)[:10])

    # Fragmented table: 052002 measured `[0, 1, 2, 5, 6]` after prefix reuse.
    assert attention._cache_view(k, v, [0, 1, 2, 5, 6], 20) is None
    # -1 padding: a block table wider than the sequence.
    assert attention._cache_view(k, v, [0, 1, -1, -1], 16) is None
    # ... but padding *past* `length` is irrelevant: only the blocks covering
    # `length` are inspected, so a wide table with a short sequence still hits.
    padded_view, _ = attention._cache_view(k, v, [0, 1, -1, -1], 8)
    assert torch.equal(padded_view, k.view(-1, heads, dim)[:8])
    # Leading -1 is the "nothing cached yet" shape.
    assert attention._cache_view(k, v, [-1, -1], 0) is None
    # A table that starts late is still contiguous *within itself*; the view is
    # taken at its own offset, which keeps the arithmetic honest.
    offset_view, _ = attention._cache_view(k, v, [3, 4, 5], 4)
    assert torch.equal(offset_view, k.view(-1, heads, dim)[12:16])


def test_b8_never_calls_the_single_sequence_path(tiny_model, monkeypatch):
    """A b8 step is 0 calls in both prefix-cache configurations."""
    for prefix in (False, True):
        calls = _counting_cache_view(monkeypatch)
        llm = build_llm(tiny_model, max_num_seqs=8, enable_prefix_caching=prefix)
        try:
            llm.generate(
                [[3, 4, 5, 6, 7, 8]] * 8,
                SamplingParams(max_tokens=4, temperature=0.0, ignore_eos=True),
                use_tqdm=False,
            )
        finally:
            llm.exit()
        assert calls["n"] == 0, (
            f"prefix_caching={prefix}: b8 called _cache_view {calls['n']} times; "
            "a b8 hit count is not measurable"
        )


def test_b1_prefix_off_hits_every_layer_step(tiny_model, monkeypatch):
    """b1 with prefix caching off: every layer of every decode step is a view.

    5 requests x 15 decode steps x 28 layers is the shape of 225740's 2100 --
    a *single-sequence* count.  The tiny model has 2 layers, so the pinned
    number is 2 sequential requests x 3 decode steps x 2 layers.
    """
    prompt = [3, 4, 5, 6, 7, 8]
    params = SamplingParams(max_tokens=4, temperature=0.0, ignore_eos=True)
    calls = _counting_cache_view(monkeypatch)
    llm = build_llm(tiny_model, enable_prefix_caching=False)
    num_layers = llm.config.num_hidden_layers
    try:
        for _ in range(2):
            llm.generate([prompt], params, use_tqdm=False)
    finally:
        llm.exit()

    assert calls["n"] == 2 * (params.max_tokens - 1) * num_layers
    assert calls["misses"] == 0
    assert calls["hits"] == calls["n"]

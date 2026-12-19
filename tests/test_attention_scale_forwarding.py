"""``Attention.scale`` must actually reach SDPA on the naive CPU backend.

The flash backend passes ``softmax_scale=self.scale``
(``mini_vllm/layers/attention.py`` in ``_flash_forward``), but the portable
path used to drop it: ``_sdpa`` had no ``scale`` parameter, ``_naive_prefill``
accepted ``scale`` and never read it, and ``_naive_decode`` had no such
parameter at all.  Every one of those call sites therefore silently used
torch's default ``1/sqrt(E)``, so any scale other than ``head_dim**-0.5``
(rope/YaRN variants, a custom ``softmax_scale``, non-square head layouts) was
ignored without an error -- the worst possible failure mode.

These tests pin both halves of the contract:

* the default is bit-identical to torch (``scale=None`` is a no-op), and
* a non-default scale demonstrably changes the result on every branch
  (batch==1, batched uniform, batched ragged, prefill plain-causal and
  prefill mid-sequence).
"""

import torch

from mini_vllm.layers import attention as A

H, HKV, D, BLOCK, BLOCKS = 8, 4, 16, 32, 256
SCALE = D ** -0.5


def _cache(seed=0):
    gen = torch.Generator().manual_seed(seed)
    k = torch.randn(BLOCKS, BLOCK, HKV, D, generator=gen, dtype=torch.float64)
    v = torch.randn(BLOCKS, BLOCK, HKV, D, generator=gen, dtype=torch.float64)
    return k, v


class _DecodeCtx:
    def __init__(self, tables, lengths):
        self.block_tables = torch.tensor(tables, dtype=torch.int32)
        self.context_lens = torch.tensor(lengths, dtype=torch.int32)
        self.mirror_index = None
        self.mirror_rows = None


class _PrefillCtx:
    def __init__(self, seqlens_q, seqlens_k):
        self.cu_seqlens_q = torch.tensor([0] + list(torch.tensor(seqlens_q).cumsum(0).tolist()), dtype=torch.int32)
        self.cu_seqlens_k = torch.tensor([0] + list(torch.tensor(seqlens_k).cumsum(0).tolist()), dtype=torch.int32)
        self.block_tables = None


def _manual(q, k, v, scale, mask=None):
    """Reference attention with an explicit scale, no F.sdpa involved."""
    q, k, v = q.transpose(0, 1).unsqueeze(0), k.transpose(0, 1).unsqueeze(0), v.transpose(0, 1).unsqueeze(0)
    repeat = q.size(1) // k.size(1)  # grouped-query: expand KV heads like _sdpa does
    k = k.repeat_interleave(repeat, dim=1)
    v = v.repeat_interleave(repeat, dim=1)
    scores = (q @ k.transpose(-1, -2)) * scale
    if mask is not None:
        scores = scores.masked_fill(~mask.unsqueeze(0).unsqueeze(0), float("-inf"))
    return torch.softmax(scores, dim=-1) @ v


def test_default_scale_is_bit_identical_to_torch_default():
    """``scale=None`` must stay a no-op: the shipped config is bit-neutral."""
    k_cache, v_cache = _cache()
    q = torch.randn(4, H, D, generator=torch.Generator().manual_seed(3), dtype=torch.float64)
    ctx = _DecodeCtx([[0, 1, 2, 3]], [100])
    explicit = A._naive_decode(q, k_cache, v_cache, ctx, scale=SCALE)
    implicit = A._naive_decode(q, k_cache, v_cache, ctx)
    assert torch.equal(explicit, implicit)


def test_batch1_decode_uses_the_passed_scale():
    k_cache, v_cache = _cache()
    q = torch.randn(1, H, D, generator=torch.Generator().manual_seed(4), dtype=torch.float64)
    ctx = _DecodeCtx([[0, 1, 2, 3]], [100])
    got = A._naive_decode(q, k_cache, v_cache, ctx, scale=1.0)
    k_i, v_i = A._gather_cached(k_cache, v_cache, [0, 1, 2, 3], 100)
    want = _manual(q, k_i, v_i, 1.0).squeeze(0).transpose(0, 1)
    assert torch.allclose(got, want, atol=1e-12), (got - want).abs().max()


def _per_row_decode(q, k_cache, v_cache, tables, lengths, scale):
    """Each row through the batch==1 path, which the manual reference pins."""
    rows = []
    for i, (table, length) in enumerate(zip(tables, lengths)):
        row_ctx = _DecodeCtx([table], [length])
        rows.append(A._naive_decode(q[i : i + 1], k_cache, v_cache, row_ctx, scale=scale))
    return torch.cat(rows, 0)


def test_batched_uniform_decode_uses_the_passed_scale():
    """Equal context lengths take the unmasked ``_sdpa(q_b, k_b, v_b)`` branch."""
    k_cache, v_cache = _cache()
    q = torch.randn(3, H, D, generator=torch.Generator().manual_seed(5), dtype=torch.float64)
    tables, lengths = [[0, 1, 2], [4, 5, 6], [8, 9, 10]], [90, 90, 90]
    ctx = _DecodeCtx(tables, lengths)
    got = A._naive_decode(q, k_cache, v_cache, ctx, scale=1.0)
    default = A._naive_decode(q, k_cache, v_cache, ctx, scale=SCALE)
    assert not torch.allclose(got, default, atol=1e-9), "uniform branch ignored scale="
    assert torch.allclose(got, _per_row_decode(q, k_cache, v_cache, tables, lengths, 1.0), atol=1e-12)


def test_batched_ragged_decode_uses_the_passed_scale():
    """Unequal lengths take the key-mask branch; it must forward scale too."""
    k_cache, v_cache = _cache()
    q = torch.randn(3, H, D, generator=torch.Generator().manual_seed(6), dtype=torch.float64)
    tables, lengths = [[0, 1, 2], [4, 5, 6], [8, 9, 10]], [90, 70, 50]
    ctx = _DecodeCtx(tables, lengths)
    got = A._naive_decode(q, k_cache, v_cache, ctx, scale=0.5)
    default = A._naive_decode(q, k_cache, v_cache, ctx, scale=SCALE)
    assert not torch.allclose(got, default, atol=1e-9), "ragged branch ignored scale="
    # Rows are padded to max_len and masked, so the padded positions must not
    # leak: each row has to match that row decoded alone at the same scale.
    assert got.shape == (3, H, D)
    assert torch.allclose(got, _per_row_decode(q, k_cache, v_cache, tables, lengths, 0.5), atol=1e-12)


def test_prefill_forwards_the_scale_on_both_mask_branches():
    """``_naive_prefill`` received ``scale`` and used to throw it away."""
    k_cache, v_cache = _cache()
    q = torch.randn(6, H, D, generator=torch.Generator().manual_seed(7), dtype=torch.float64)
    k = torch.randn(6, HKV, D, generator=torch.Generator().manual_seed(8), dtype=torch.float64)
    v = torch.randn(6, HKV, D, generator=torch.Generator().manual_seed(9), dtype=torch.float64)
    # plain-causal branch (first_pos == 0 and seqlen_q == seqlen_k)
    plain = _PrefillCtx([6], [6])
    got_plain = A._naive_prefill(q, k, v, k_cache, v_cache, plain, 1.0)
    default_plain = A._naive_prefill(q, k, v, k_cache, v_cache, plain, SCALE)
    assert not torch.allclose(got_plain, default_plain, atol=1e-9), "prefill ignored scale="
    # mid-sequence branch (explicit keys mask): 3 new queries on top of 3 keys
    mid = _PrefillCtx([3], [6])
    got_mid = A._naive_prefill(q, k, v, k_cache, v_cache, mid, 1.0)
    default_mid = A._naive_prefill(q, k, v, k_cache, v_cache, mid, SCALE)
    assert not torch.allclose(got_mid, default_mid, atol=1e-9), "mid-sequence prefill ignored scale="

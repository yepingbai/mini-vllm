"""Correctness of batched (b>1) decode attention with RAGGED context lengths.

MARKER: ragged-decode-keymask-pin-120804

`mini_vllm.layers.attention._naive_decode` pads the gathered KV of a decode
batch to `max(context_lens)` and then either

  * takes the unmasked SDPA branch when every row has the same length, or
  * builds `key_mask = arange(max_len) < context_lens` and masks the padding
    (attention.py:230,233-234).

The gate never exercises the masked branch: all 8 prompts in the decode phase
are exactly 128 tokens, so `all(length == max_len ...)` is always true.  On the
real backend (naive is the default on CPU, and the fallback everywhere else)
production batches *do* have ragged lengths, so an off-by-one in the mask, a
dropped mask, or a broken paged gather silently changes every generated token
for the shorter rows.  There is no value check anywhere for that branch.

These tests call the module-level function directly with the allocator's real
layout conventions: int32 block tables, `-1` padding in unused block slots and
non-contiguous, scrambled block ids (that is what prefix-cache-off production
looks like once blocks are freed/reused).  The reference is computed per row
from the block table with an explicit block gather and float64 attention, so it
shares no indexing/attention code with the implementation under test.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mini_vllm.layers import attention as A  # noqa: E402

MARKER = "ragged-decode-keymask-pin-120804"
SEED = 120804

H, HKV, D = 16, 8, 128
BLOCK = 32
BLOCKS = 40

# Ragged on purpose: block-aligned/unaligned, shorter and longer than one
# block, one row equal to max_len and two sharing a block count.
RAGGED = (60, 61, 63, 64, 65, 70, 96, 128)
# Max 4 block slots per row, padded with -1 exactly like model_runner.py:221.
MAX_SLOTS = 4


def _cache(seed=SEED):
    gen = torch.Generator().manual_seed(seed)
    k = torch.randn(BLOCKS, BLOCK, HKV, D, generator=gen)
    v = torch.randn(BLOCKS, BLOCK, HKV, D, generator=gen)
    return k, v


def _block_tables(lengths):
    """Scrambled, non-contiguous, -1-padded int32 block tables."""
    gen = torch.Generator().manual_seed(SEED + 1)
    needed = [(length + BLOCK - 1) // BLOCK for length in lengths]
    pool = torch.randperm(BLOCKS, generator=gen)[: sum(needed)].tolist()
    tables = torch.full((len(lengths), MAX_SLOTS), -1, dtype=torch.int32)
    cursor = 0
    for row, count in enumerate(needed):
        tables[row, :count] = torch.tensor(pool[cursor : cursor + count], dtype=torch.int32)
        cursor += count
    return tables


class _Ctx:
    """Minimal stand-in for `mini_vllm.utils.context.Context`.

    Passing a plain object keeps the test off the module-global context, so it
    cannot leak state into other tests (or be affected by test ordering).
    """

    def __init__(self, tables, lengths):
        self.block_tables = tables
        self.context_lens = torch.tensor(lengths, dtype=torch.int32)


def _reference(q, k_cache, v_cache, tables, lengths):
    """Per-row attention over exactly `length` valid tokens, in float64."""
    scale = q.size(-1) ** -0.5
    group = H // HKV
    out = []
    for row, length in enumerate(lengths):
        ids = [int(b) for b in tables[row].tolist() if b >= 0]
        k = torch.cat([k_cache[b] for b in ids], dim=0)[:length]
        v = torch.cat([v_cache[b] for b in ids], dim=0)[:length]
        assert k.size(0) == length
        kk = k.repeat_interleave(group, dim=1).permute(1, 0, 2).double()
        vv = v.repeat_interleave(group, dim=1).permute(1, 0, 2).double()
        scores = torch.einsum("hd,hld->hl", q[row].double(), kk) * scale
        probs = torch.softmax(scores, dim=-1)
        out.append(torch.einsum("hl,hld->hd", probs, vv))
    return torch.stack(out).float()


def _spy_sdpa(monkeypatch):
    calls: list[object] = []
    real = A._sdpa

    def spy(q, k, v, mask=None, is_causal=False, scale=None):
        calls.append(mask)
        return real(q, k, v, mask=mask, is_causal=is_causal, scale=scale)

    monkeypatch.setattr(A, "_sdpa", spy)
    return calls


def _setup(lengths):
    k_cache, v_cache = _cache()
    tables = _block_tables(lengths)
    q = torch.randn(len(lengths), H, D, generator=torch.Generator().manual_seed(SEED + 2))
    return q, k_cache, v_cache, tables


def test_ragged_batch_takes_key_mask_branch_and_matches_reference(monkeypatch):
    lengths = list(RAGGED)
    q, k_cache, v_cache, tables = _setup(lengths)
    context = _Ctx(tables, lengths)
    tables_before = context.block_tables.clone()
    lens_before = context.context_lens.clone()

    calls = _spy_sdpa(monkeypatch)
    got = A._naive_decode(q, k_cache, v_cache, context)

    # Exactly one batched SDPA call, and it must carry the per-row key mask.
    assert len(calls) == 1, len(calls)
    mask = calls[0]
    assert mask is not None, "ragged batch fell through to the unmasked branch"
    assert mask.dtype is torch.bool
    assert tuple(mask.shape) == (len(lengths), 1, 1, max(lengths)), mask.shape
    # The mask must be exactly "position < own length", not batch-wide.
    expected_mask = torch.arange(max(lengths)).unsqueeze(0) < context.context_lens.unsqueeze(1)
    assert torch.equal(mask.view(len(lengths), max(lengths)), expected_mask)

    ref = _reference(q, k_cache, v_cache, tables, lengths)
    assert got.shape == (len(lengths), H, D)
    torch.testing.assert_close(got, ref, rtol=1e-5, atol=1e-5)

    # The decode step must not mutate the caller's int32 metadata in place.
    assert torch.equal(context.block_tables, tables_before)
    assert torch.equal(context.context_lens, lens_before)


def test_equal_length_batch_keeps_the_unmasked_branch(monkeypatch):
    # Pins the branch split: the masked branch above is only worth testing if
    # the equal-length case is still the cheap unmasked call.
    lengths = [128] * 8
    q, k_cache, v_cache, tables = _setup(lengths)
    context = _Ctx(tables, lengths)

    calls = _spy_sdpa(monkeypatch)
    got = A._naive_decode(q, k_cache, v_cache, context)

    assert len(calls) == 1
    assert calls[0] is None, "equal-length decode paid for a key mask"
    torch.testing.assert_close(
        got, _reference(q, k_cache, v_cache, tables, lengths), rtol=1e-5, atol=1e-5
    )


def test_each_row_is_independent_of_the_batch_max(monkeypatch):
    # A row at max_len must be unaffected by its short neighbours, and a short
    # row must not see the padding blocks that the b>1 path clamps to block 0.
    lengths = list(RAGGED)
    q, k_cache, v_cache, tables = _setup(lengths)
    context = _Ctx(tables, lengths)
    _spy_sdpa(monkeypatch)
    got = A._naive_decode(q, k_cache, v_cache, context)

    for row in (0, 4, len(lengths) - 1):
        one = A._naive_decode(
            q[row : row + 1], k_cache, v_cache, _Ctx(tables[row : row + 1], [lengths[row]])
        )
        torch.testing.assert_close(got[row : row + 1], one, rtol=1e-5, atol=1e-5)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))

"""CPU KV-path fast paths must be value-identical to the general gather/scatter."""

import pytest
import torch

from mini_vllm.layers import attention as A

H, HKV, D, BLOCK, BLOCKS = 16, 8, 128, 32, 256


def _cache(seed=0):
    gen = torch.Generator().manual_seed(seed)
    k = torch.randn(BLOCKS, BLOCK, HKV, D, generator=gen)
    v = torch.randn(BLOCKS, BLOCK, HKV, D, generator=gen)
    return k, v


class _Ctx:
    def __init__(self, block_table, length):
        self.block_tables = torch.tensor([block_table], dtype=torch.int32)
        self.context_lens = torch.tensor([length], dtype=torch.int32)


def _reference(q, k_cache, v_cache, block_table, length):
    k_i, v_i = A._gather_cached(k_cache, v_cache, block_table, length)
    o = A._sdpa(
        q.transpose(0, 1).unsqueeze(0),
        k_i.transpose(0, 1).unsqueeze(0),
        v_i.transpose(0, 1).unsqueeze(0),
    )
    return o.squeeze(0).transpose(0, 1)


def test_cache_view_contiguous_returns_view():
    k_cache, v_cache = _cache()
    k_i, v_i = A._cache_view(k_cache, v_cache, [3, 4, 5, 6, 7], 130)
    assert k_i.shape == (130, HKV, D)
    assert k_i.data_ptr() == k_cache.view(-1, HKV, D).data_ptr() + 3 * BLOCK * HKV * D * 4


def test_cache_view_refuses_a_table_shorter_than_the_request():
    k_cache, v_cache = _cache()
    # 130 tokens need ceil(130/32) == 5 blocks; four ids declare only 128 of them, so the
    # view would read rows 128-129 out of block 7, which the table never names.
    assert A._cache_view(k_cache, v_cache, [3, 4, 5, 6], 130) is None
    assert A._cache_view(k_cache, v_cache, [3, 4, 5, 6, 7], 130) is not None


def test_cache_view_rejects_fragmented_and_padded():
    k_cache, v_cache = _cache()
    assert A._cache_view(k_cache, v_cache, [0, 7, 3, 9], 128) is None
    assert A._cache_view(k_cache, v_cache, [0, 1, 2, -1], 128) is None
    assert A._cache_view(k_cache, v_cache, [8, 9, 20, 11], 128) is None
    assert A._cache_view(k_cache, v_cache, [], 8) is None


def test_decode_batch1_matches_gather_for_every_layout():
    k_cache, v_cache = _cache()
    q = torch.randn(1, H, D)
    for block_table, length in ([[0, 1, 2, 3, 4], 160], [[0, 1, 2, 3], 128], [[0, 7, 3, 9], 128]):
        got = A._naive_decode(q, k_cache, v_cache, _Ctx(block_table, length))
        ref = _reference(q, k_cache, v_cache, block_table, length)
        assert torch.equal(got, ref), block_table


def test_gather_refuses_a_table_that_cannot_cover_the_request():
    k_cache, v_cache = _cache()
    # 128 tokens need ceil(128/32) == 4 blocks; the table declares 0, 1, 2 and a
    # -1 placeholder, i.e. three real blocks and 96 of the 128 requested rows.
    # Returning the 96 rows it can find is a silent 25% truncation of the
    # context, and the answer built on it is wrong, not short.
    with pytest.raises(RuntimeError, match="covers 3 of the 4 blocks"):
        A._gather_cached(k_cache, v_cache, [0, 1, 2, -1], 128)
    # A table with no placeholder at all is refused the same way: three blocks
    # cannot name 96 tokens of a 160-token read.
    with pytest.raises(RuntimeError, match="covers 3 of the 5 blocks"):
        A._gather_cached(k_cache, v_cache, [0, 1, 2], 160)
    # The boundary stays exact: four blocks cover 128 tokens, five cover 160.
    for table, length in ([[0, 1, 2, 3], 128], [[0, 1, 2, 3, 4], 160], [[0, 7, 3, 9], 128]):
        k_i, v_i = A._gather_cached(k_cache, v_cache, table, length)
        assert k_i.shape == (length, HKV, D)
        assert v_i.shape == (length, HKV, D)
    # And the decode face of the same request fails loudly instead of decoding
    # a context it never read.
    q = torch.randn(1, H, D)
    with pytest.raises(RuntimeError, match="covers 3 of the 4 blocks"):
        A._naive_decode(q, k_cache, v_cache, _Ctx([0, 1, 2, -1], 128))


def test_store_kvcache_fast_path_matches_masked_path():
    k_cache, v_cache = _cache()
    slots = torch.tensor([3, 10, 11, 200], dtype=torch.int32)
    key, value = torch.randn(4, HKV, D), torch.randn(4, HKV, D)

    fast_k, fast_v = k_cache.clone(), v_cache.clone()
    A._store_kvcache_torch(key, value, fast_k, fast_v, slots)

    slow_k, slow_v = k_cache.clone(), v_cache.clone()
    mask = slots != -1
    long_slots = slots[mask].to(torch.long)
    slow_k.view(-1, HKV, D).index_copy_(0, long_slots, key[mask].to(torch.float32))
    slow_v.view(-1, HKV, D).index_copy_(0, long_slots, value[mask].to(torch.float32))

    assert torch.equal(fast_k, slow_k)
    assert torch.equal(fast_v, slow_v)


def test_store_kvcache_still_skips_minus_one_slots():
    k_cache, v_cache = _cache()
    slots = torch.tensor([5, -1, 7, -1], dtype=torch.int32)
    key, value = torch.randn(4, HKV, D), torch.randn(4, HKV, D)
    got_k = k_cache.clone()
    A._store_kvcache_torch(key, value, got_k, v_cache.clone(), slots)

    flat_before = k_cache.view(-1, HKV, D)
    flat_after = got_k.view(-1, HKV, D)
    assert torch.equal(flat_after[5], key[0])
    assert torch.equal(flat_after[7], key[2])
    untouched = [i for i in range(flat_before.size(0)) if i not in (5, 7)]
    assert torch.equal(flat_after[untouched], flat_before[untouched])

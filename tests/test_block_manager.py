import pytest

from mini_vllm.engine.block_manager import BlockManager
from mini_vllm.engine.sequence import Sequence
from mini_vllm.sampling_params import SamplingParams


def make_seq(token_ids, block_size=4, max_tokens=8):
    Sequence.set_block_size(block_size)
    return Sequence(token_ids, SamplingParams(max_tokens=max_tokens, ignore_eos=True))


@pytest.fixture
def manager():
    return BlockManager(num_blocks=8, block_size=4, enable_prefix_caching=False)


def test_allocate_hands_out_distinct_blocks(manager):
    a = make_seq([1, 2, 3, 4, 5])
    b = make_seq([1, 2, 3, 4, 5, 6])

    assert manager.can_allocate(a) == 0
    manager.allocate(a, 0)
    manager.allocate(b, 0)

    assert len(a.block_table) == 2
    assert len(b.block_table) == 2
    assert set(a.block_table).isdisjoint(b.block_table)
    assert manager.num_free_blocks == 4


def test_deallocate_returns_blocks(manager):
    seq = make_seq([1, 2, 3, 4, 5, 6, 7, 8, 9])
    manager.allocate(seq, 0)
    assert manager.num_free_blocks == 5

    manager.deallocate(seq)
    assert manager.num_free_blocks == 8
    assert seq.block_table == []
    assert seq.num_cached_tokens == 0


def test_out_of_blocks_is_reported(manager):
    for _ in range(4):
        seq = make_seq([1, 2, 3, 4, 5])
        assert manager.can_allocate(seq) == 0
        manager.allocate(seq, 0)

    assert manager.can_allocate(make_seq([1, 2, 3, 4, 5])) == -1


def test_prefix_cache_reuses_full_blocks():
    manager = BlockManager(num_blocks=16, block_size=4, enable_prefix_caching=True)
    first = make_seq([1, 2, 3, 4, 5, 6, 7, 8, 9])
    manager.allocate(first, 0)
    # Pretend the prefill covered the whole prompt: two full blocks are hashed,
    # the partially filled third block is not.
    first.num_cached_tokens = 0
    first.num_scheduled_tokens = 9
    manager.hash_blocks(first)

    second = make_seq([1, 2, 3, 4, 5, 6, 7, 8, 9])
    assert manager.can_allocate(second) == 2
    manager.allocate(second, 2)
    assert second.block_table[:2] == first.block_table[:2]
    assert second.block_table[2] != first.block_table[2]
    assert second.num_cached_tokens == 8
    # Sharing the cached blocks must not consume extra blocks.
    assert manager.num_free_blocks == 12


def test_prefix_cache_miss_on_different_tokens():
    manager = BlockManager(num_blocks=16, block_size=4, enable_prefix_caching=True)
    first = make_seq([1, 2, 3, 4, 5, 6, 7, 8])
    manager.allocate(first, 0)
    first.num_cached_tokens = 0
    first.num_scheduled_tokens = 8
    manager.hash_blocks(first)

    second = make_seq([1, 2, 3, 4, 5, 6, 7, 99])
    assert manager.can_allocate(second) == 1
    manager.allocate(second, 1)
    assert second.block_table[0] == first.block_table[0]
    assert second.block_table[1] not in first.block_table


def test_cached_blocks_survive_deallocation():
    manager = BlockManager(num_blocks=16, block_size=4, enable_prefix_caching=True)
    seq = make_seq([1, 2, 3, 4, 5, 6, 7, 8])
    manager.allocate(seq, 0)
    seq.num_cached_tokens = 0
    seq.num_scheduled_tokens = 8
    manager.hash_blocks(seq)
    cached = list(seq.block_table)
    hashes = {manager.blocks[b].hash for b in cached}

    manager.deallocate(seq)
    assert manager.num_free_blocks == 16
    assert hashes <= set(manager.hash_to_block_id)


def test_prefix_caching_disabled_never_reuses():
    manager = BlockManager(num_blocks=16, block_size=4, enable_prefix_caching=False)
    first = make_seq([1, 2, 3, 4, 5, 6, 7, 8])
    manager.allocate(first, 0)
    first.num_scheduled_tokens = 8
    manager.hash_blocks(first)

    second = make_seq([1, 2, 3, 4, 5, 6, 7, 8])
    assert manager.can_allocate(second) == 0
    manager.allocate(second, 0)
    assert set(second.block_table).isdisjoint(first.block_table)


def test_append_into_partial_block(manager):
    seq = make_seq([1, 2, 3, 4, 5])
    manager.allocate(seq, 0)
    assert seq.last_block_num_tokens == 1

    # Filling the rest of the last block needs no allocation.
    for token in (6, 7, 8):
        seq.append_token(token)
    assert len(seq) % 4 == 0
    assert manager.can_append(seq) is True
    manager.may_append(seq)
    assert len(seq.block_table) == 2

    # The token that starts a new block does need one.
    seq.append_token(9)
    assert len(seq) % 4 == 1
    assert manager.can_append(seq) is True
    manager.may_append(seq)
    assert len(seq.block_table) == 3


def test_append_fails_without_free_blocks():
    manager = BlockManager(num_blocks=2, block_size=4, enable_prefix_caching=False)
    seq = make_seq([1, 2, 3, 4, 5, 6, 7, 8])
    manager.allocate(seq, 0)
    seq.append_token(9)
    assert manager.can_append(seq) is False


def test_kv_cache_usage_ratio(manager):
    assert manager.kv_cache_usage == 0.0
    seq = make_seq([1, 2, 3, 4, 5, 6, 7, 8, 9])
    manager.allocate(seq, 0)
    assert manager.kv_cache_usage == pytest.approx(3 / 8)


def test_compute_hash_is_stable_and_prefix_sensitive():
    a = BlockManager.compute_hash([1, 2, 3, 4])
    b = BlockManager.compute_hash([1, 2, 3, 4])
    assert a == b
    assert BlockManager.compute_hash([1, 2, 3, 5]) != a
    assert BlockManager.compute_hash([1, 2, 3, 4], prefix=a) != a


def test_deallocate_shared_block_decrements_without_freeing():
    """A block shared via prefix caching must survive one deallocate.

    ``deallocate`` walks the whole table on every finish, so a shared block whose
    ref_count is still positive must be dropped from the table but kept off the
    free list; otherwise the other request keeps reading recycled memory.
    """
    manager = BlockManager(num_blocks=8, block_size=4, enable_prefix_caching=True)
    first = make_seq([1, 2, 3, 4, 5, 6, 7, 8])
    manager.allocate(first, 0)
    first.num_scheduled_tokens = 8
    manager.hash_blocks(first)

    second = make_seq([1, 2, 3, 4, 5, 6, 7, 9])
    assert manager.can_allocate(second) == 1
    manager.allocate(second, 1)

    shared = first.block_table[0]
    assert second.block_table[0] == shared
    assert manager.blocks[shared].ref_count == 2
    assert manager.num_free_blocks == 5

    manager.deallocate(first)
    assert manager.num_free_blocks == 6
    assert manager.blocks[shared].ref_count == 1
    assert shared not in manager.free_block_ids
    assert first.block_table == []

    manager.deallocate(second)
    assert manager.num_free_blocks == 8
    assert manager.blocks[shared].ref_count == 0
    assert shared in manager.free_block_ids


def test_can_allocate_refuses_when_a_shared_prefix_still_does_not_fit():
    """A full pool must refuse even when the request shares a cached prefix.

    ``can_allocate`` is the only place the scheduler learns the pool is
    exhausted.  With prefix caching on it counts a matching prefix as free only
    while that block is still in use, so the check has to compare the free pool
    against the *remaining* new blocks instead of ``seq.num_blocks``.  The
    refusal must also leave the table untouched: it answers a capacity question,
    it does not half-allocate.
    """
    manager = BlockManager(num_blocks=4, block_size=2, enable_prefix_caching=True)

    first = make_seq([1, 2, 3, 4], block_size=2)
    assert manager.can_allocate(first) == 0
    manager.allocate(first, 0)
    first.num_scheduled_tokens = first.num_tokens
    manager.hash_blocks(first)  # registers the [1, 2] prefix
    shared = first.block_table[0]

    filler = make_seq([5, 6, 7, 8], block_size=2)
    assert manager.can_allocate(filler) == 0
    manager.allocate(filler, 0)
    assert manager.num_free_blocks == 0

    # Shares [1, 2] but still needs one fresh block, and there is none left.
    third = make_seq([1, 2, 9, 10], block_size=2)
    assert manager.can_allocate(third) == -1
    assert third.block_table == []
    assert manager.num_free_blocks == 0

    # The refusal was about capacity, not about the prefix: once the owner
    # finishes, the same sequence is admitted and the block is reused.
    manager.deallocate(first)
    assert manager.can_allocate(third) == 1
    manager.allocate(third, 1)
    assert third.block_table[0] == shared
    assert manager.blocks[shared].ref_count == 1
    assert manager.num_free_blocks == 0


@pytest.mark.parametrize("enable_prefix_caching", [False, True])
def test_block_size_one_allocates_one_block_per_decode_token(enable_prefix_caching):
    """Every decode token must get its own block when ``block_size == 1``.

    ``block_size=1`` is a legal configuration, but ``len(seq) % 1`` is never 1,
    so the old "starts a new block" test never fired: the block table froze at
    the prompt length while the sequence kept growing.  With prefix caching on
    that indexes past ``block_table`` inside ``hash_blocks`` (IndexError); with
    it off, every later token's slot maps into the last block it does own, so
    the KV writes silently overwrite each other.
    """
    manager = BlockManager(num_blocks=64, block_size=1, enable_prefix_caching=enable_prefix_caching)
    seq = make_seq([1, 2, 3, 4], block_size=1)
    assert manager.can_allocate(seq) == 0
    manager.allocate(seq, 0)
    assert len(seq.block_table) == len(seq) == 4

    for _ in range(6):
        assert manager.can_append(seq)
        manager.may_append(seq)
        # The block owning the token this step writes must already exist.
        assert len(seq.block_table) == len(seq)
        seq.num_scheduled_tokens = 1
        manager.hash_blocks(seq)
        seq.num_cached_tokens += 1
        seq.num_scheduled_tokens = 0
        seq.append_token(7)

    # The freshly appended token has no block yet: it is allocated by the
    # next step.  Every earlier token owns exactly one.
    assert len(seq.block_table) == len(seq) - 1 == 9

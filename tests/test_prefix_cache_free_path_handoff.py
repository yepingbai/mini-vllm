"""A freed block must leave its prefix hash with the live twin, not with itself.

``_allocate_block`` retracts a recycled block's prefix hash, but
``_deallocate_block`` -- the path nearly every sequence takes, since it frees
blocks when a request finishes -- only discarded the block id from
``used_block_ids`` and pushed it onto the free list.  A freed block keeps its
``hash`` and ``token_ids`` on purpose (that is what makes a finished request's
KV reusable), so when the freed block owned the ``hash_to_block_id`` entry the
index kept pointing at a *free* block while a live twin held the same KV.

``can_allocate`` reads that entry, matches the token ids (they still match,
because the block was never recycled), counts a cached block -- but discounts
``num_new_blocks`` only when the owner is in ``used_block_ids``.  The same
prefix is therefore charged as a brand new block on top of the blocks already
resident, and a request that fits is refused:

    A and B are identical two-block prompts; B registers last and owns both
    hashes.  B finishes, so 2 of 4 blocks are free.  A third prompt that is
    A's prefix plus one more block needs 3 blocks, of which 2 are resident in
    live A -- one fresh block would suffice -- yet ``can_allocate`` returns -1
    and the scheduler raises "KV cache is too small".

Handing the entry to the live twin is a *preference*, not a retraction: the
controls pin that a freed block with no live twin keeps the entry (otherwise
finished-request reuse would silently die, which is what
``test_block_manager.py::test_cached_blocks_survive_deallocation`` guards) and
that a twin which is itself free is not a holder.
"""

from mini_vllm.engine.block_manager import BlockManager
from mini_vllm.engine.sequence import Sequence
from mini_vllm.sampling_params import SamplingParams

BLOCK = 4
PREFIX = list(range(1, 9))  # exactly two full blocks
LONGER = PREFIX + [9, 10, 11, 12]  # three blocks: the resident prefix + one new


def make_seq(token_ids):
    Sequence.set_block_size(BLOCK)
    return Sequence(token_ids, SamplingParams(max_tokens=8, ignore_eos=True))


def hash_all(manager, seq):
    seq.num_cached_tokens = 0
    seq.num_scheduled_tokens = len(seq)
    manager.hash_blocks(seq)


def two_live_copies():
    """A and B hold identical two-block prompts; B owns the index (it hashed last)."""
    manager = BlockManager(num_blocks=4, block_size=BLOCK, enable_prefix_caching=True)

    first = make_seq(PREFIX)
    assert manager.can_allocate(first) == 0
    manager.allocate(first, 0)

    # Allocated before any hashing, so it gets its own blocks rather than a share.
    second = make_seq(PREFIX)
    assert manager.can_allocate(second) == 0
    manager.allocate(second, 0)

    hash_all(manager, first)
    hash_all(manager, second)  # second's registration overwrites first's entries
    assert manager.num_free_blocks == 0
    return manager, first, second


def test_freed_owner_hands_its_hash_to_a_live_twin():
    manager, first, second = two_live_copies()
    h0 = manager.compute_hash(PREFIX[:BLOCK], -1)
    h1 = manager.compute_hash(PREFIX[BLOCK:], h0)

    manager.deallocate(second)
    assert manager.num_free_blocks == 2
    assert all(b.ref_count == 1 for b in (manager.blocks[i] for i in first.block_table))
    # The index now describes the live copy, not the freed one.
    assert [manager.hash_to_block_id[h] for h in (h0, h1)] == list(first.block_table)

    longer = make_seq(LONGER)
    # Two blocks are resident and shareable, so only one fresh block is needed.
    assert manager.can_allocate(longer) == 2

    manager.allocate(longer, 2)
    assert list(longer.block_table[:2]) == list(first.block_table)
    assert all(b.ref_count == 2 for b in (manager.blocks[i] for i in first.block_table))
    assert manager.num_free_blocks == 1


def test_a_freed_block_without_a_twin_keeps_its_entry():
    manager = BlockManager(num_blocks=4, block_size=BLOCK, enable_prefix_caching=True)
    only = make_seq(PREFIX)
    assert manager.can_allocate(only) == 0
    manager.allocate(only, 0)
    hash_all(manager, only)
    cached = list(only.block_table)

    manager.deallocate(only)
    assert manager.num_free_blocks == 4
    # The KV outlives the sequence, so the index must still describe it.
    assert sorted(manager.hash_to_block_id.values()) == sorted(cached)
    assert all(manager.blocks[b].ref_count == 0 for b in cached)

    # Only the first block is shareable (the last may be partially filled).
    repeat = make_seq(PREFIX)
    assert manager.can_allocate(repeat) == 1
    manager.allocate(repeat, 1)
    # Revived from the free list rather than reallocated: no fresh block burned
    # for the shared prefix, only the tail block is taken from the free list.
    assert repeat.block_table[0] == cached[0]
    assert manager.blocks[cached[0]].ref_count == 1
    assert manager.num_free_blocks == 2


def test_a_twin_that_is_also_free_is_not_a_holder():
    manager, first, second = two_live_copies()
    first_blocks = list(first.block_table)

    manager.deallocate(second)  # hands the entries to the live `first`
    manager.deallocate(first)  # no live holder left: the entries stay with `first`
    assert manager.num_free_blocks == 4
    owners = {manager.hash_to_block_id[h] for h in (_h0(manager), _h1(manager))}
    assert owners == set(first_blocks)
    # Whatever block the index names still really holds that prefix.
    for b in owners:
        assert manager.blocks[b].ref_count == 0
        assert manager.blocks[b].hash != -1
    # Reality check: once a block is actually recycled the entry must go.
    for _ in range(4):
        manager._allocate_block()
    assert all(manager.blocks[b].hash == -1 for b in first_blocks)


def _h0(manager):
    return manager.compute_hash(PREFIX[:BLOCK], -1)


def _h1(manager):
    return manager.compute_hash(PREFIX[BLOCK:], _h0(manager))

"""A prefix hash must survive the recycling of its *last registrant*.

``hash_to_block_id`` keeps one entry per prefix hash, and ``hash_blocks``
overwrites it, so when two identical prompts are resident the later registrant
owns the entry.  That is fine while both live.  It stops being fine when the
owner is retired and its blocks are recycled: ``_allocate_block`` deleted the
hash of the block it was recycling, and the deletion was unconditional once the
identity check matched -- so the entry vanished while a *live twin sequence*
still held the very same KV under the same token ids.  The index then claimed a
prefix was not cached:

    A and B are identical prompts, two blocks each, both hashed (B owns the
    index); B finishes, the free list recycles B's blocks for unrelated tokens,
    and a third identical prompt is refused with ``can_allocate() == -1`` --
    the Scheduler raises "KV cache is too small" -- although A still holds that
    exact prefix, live, with the same block hashes.

Keeping the index coherent therefore means handing the entry to a surviving
owner before dropping it, not dropping it because the current owner died.
The last test is the control: with no survivor left the entry really must go,
otherwise the index would keep a hash forever and describe blocks whose KV was
overwritten.
"""

from mini_vllm.engine.block_manager import BlockManager
from mini_vllm.engine.sequence import Sequence
from mini_vllm.sampling_params import SamplingParams

BLOCK = 4
PROMPT = list(range(1, 10))  # three blocks: two full, one partial


def make_seq(token_ids):
    Sequence.set_block_size(BLOCK)
    return Sequence(token_ids, SamplingParams(max_tokens=8, ignore_eos=True))


def hash_all(manager, seq):
    seq.num_cached_tokens = 0
    seq.num_scheduled_tokens = len(seq)
    manager.hash_blocks(seq)


def test_a_recycled_owner_hands_its_prefix_hash_to_a_live_twin():
    manager = BlockManager(num_blocks=9, block_size=BLOCK, enable_prefix_caching=True)

    first = make_seq(PROMPT)
    assert manager.can_allocate(first) == 0
    manager.allocate(first, 0)

    # The identical prompt is allocated *before* any hashing, so it gets its own
    # blocks and its registration overwrites first's entries: it becomes owner.
    second = make_seq(PROMPT)
    assert manager.can_allocate(second) == 0
    manager.allocate(second, 0)
    assert manager.num_free_blocks == 3

    for seq in (first, second):
        hash_all(manager, seq)
    first_blocks = list(first.block_table)
    second_blocks = list(second.block_table)
    hashes = [manager.blocks[b].hash for b in second_blocks[:2]]
    assert all(h != -1 for h in hashes)
    assert [manager.hash_to_block_id[h] for h in hashes] == second_blocks[:2]

    # The owner retires; its blocks stay cached (that is the point of the cache).
    # A decoy then walks the free list through every block of the owner's chain,
    # recycling each one for tokens that share nothing with them.  Retirement
    # happens in two hops only so that a little headroom survives: the point of
    # the test is the sharing decision, not exhausting the pool.
    manager.deallocate(second)
    first_decoy = make_seq(list(range(20, 32)))  # three blocks
    assert manager.can_allocate(first_decoy) == 0
    manager.allocate(first_decoy, 0)
    manager.deallocate(first_decoy)

    second_decoy = make_seq(list(range(40, 52)))  # the owner's own three blocks
    assert manager.can_allocate(second_decoy) == 0
    manager.allocate(second_decoy, 0)
    assert set(second_blocks) <= set(second_decoy.block_table)
    assert manager.num_free_blocks == 3

    # `first` is still live and still holds this exact prefix under these
    # hashes, so a third identical prompt must be told it can share it instead
    # of re-prefilling blocks whose KV is already resident.
    third = make_seq(PROMPT)
    shared = len(first_blocks) - 1  # the last block is never shared
    assert manager.can_allocate(third) == shared, (
        "the prefix index dropped a hash whose last *registrant* was recycled "
        "while a live sequence still held those blocks"
    )
    assert manager.num_free_blocks == 3


def test_the_entry_is_dropped_when_the_last_holder_is_recycled():
    """Control: no survivor -> the hash must not outlive its blocks."""
    manager = BlockManager(num_blocks=3, block_size=BLOCK, enable_prefix_caching=True)

    first = make_seq(PROMPT)
    manager.allocate(first, 0)
    hash_all(manager, first)
    blocks = list(first.block_table)[:2]  # the partial last block is not hashed
    hashes = [manager.blocks[b].hash for b in blocks]
    assert [manager.hash_to_block_id[h] for h in hashes] == blocks

    manager.deallocate(first)
    decoy = make_seq(list(range(20, 32)))  # three blocks: recycles every cached one
    assert manager.can_allocate(decoy) == 0
    manager.allocate(decoy, 0)

    assert [manager.hash_to_block_id.get(h) for h in hashes] == [None, None]
    assert all(manager.blocks[b].hash == -1 for b in blocks)


def test_a_shared_prefix_is_reused_without_touching_the_free_list():
    """The same story through the normal path: a hit costs no new blocks."""
    manager = BlockManager(num_blocks=8, block_size=BLOCK, enable_prefix_caching=True)

    first = make_seq(PROMPT)
    manager.allocate(first, 0)
    hash_all(manager, first)
    blocks = list(first.block_table)
    shared = len(blocks) - 1
    free = manager.num_free_blocks

    second = make_seq(PROMPT)
    assert manager.can_allocate(second) == shared
    manager.allocate(second, shared)
    assert second.block_table[:shared] == blocks[:shared]
    # only the unshared tail costs blocks
    assert manager.num_free_blocks == free - (len(blocks) - shared)
    assert [manager.blocks[b].ref_count for b in blocks[:shared]] == [2, 2]

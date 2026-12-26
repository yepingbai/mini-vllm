"""Pin prefix-index ownership when a hashed block is recycled.

``BlockManager._allocate_block`` deletes a recycled block's entry from
``hash_to_block_id`` when -- and only when -- that block is still the owner of
the entry.  Blocks keep their hash after ``deallocate`` so their KV stays
reusable (``test_cached_blocks_survive_deallocation``), therefore *every*
recycled block would otherwise leave a dangling ``hash -> block_id`` entry that
no longer describes the block's contents.  Prefix caching is on by default
(``Config.enable_prefix_caching = True``), so a plain ``LLM`` client that
repeats prompts recycles hashed blocks on the normal path.

Invariant under test: the prefix index is coherent -- each entry maps a hash to
the one block that currently owns that hash -- and a block that has been handed
out for different tokens retracts its old entry instead of keeping it forever.
"""

from mini_vllm.engine.block_manager import BlockManager
from mini_vllm.engine.sequence import Sequence
from mini_vllm.sampling_params import SamplingParams

BLOCK = 4


def make_seq(token_ids):
    Sequence.set_block_size(BLOCK)
    return Sequence(token_ids, SamplingParams(max_tokens=8, ignore_eos=True))


def test_recycled_block_retracts_its_prefix_hash():
    manager = BlockManager(num_blocks=4, block_size=BLOCK, enable_prefix_caching=True)

    # 9 tokens -> 3 blocks; the prefill covered 8 tokens -> blocks 0 and 1 are
    # complete and get registered in the prefix index, block 2 is partial.
    first = make_seq(list(range(1, 10)))
    assert manager.can_allocate(first) == 0
    manager.allocate(first, 0)
    first.num_cached_tokens = 0
    first.num_scheduled_tokens = 8
    manager.hash_blocks(first)

    cached = list(first.block_table[:2])
    hashes = [manager.blocks[b].hash for b in cached]
    assert all(h != -1 for h in hashes)
    assert [manager.hash_to_block_id[h] for h in hashes] == cached

    # Deallocation frees the blocks but keeps them cached and indexed, so a
    # repeated prompt can still share their KV.
    manager.deallocate(first)
    assert manager.num_free_blocks == 4
    assert [manager.hash_to_block_id[h] for h in hashes] == cached

    # A request that shares nothing with `first` consumes the whole free list,
    # so every cached block is recycled for different tokens.
    decoy = make_seq(list(range(20, 36)))  # 16 tokens -> 4 blocks
    assert manager.can_allocate(decoy) == 0
    manager.allocate(decoy, 0)
    assert set(cached) <= set(decoy.block_table)
    assert manager.num_free_blocks == 0

    # A recycled block reset() its hash, so it cannot still own the old entry:
    # the index must have dropped those hashes instead of keeping them forever.
    assert manager.hash_to_block_id == {}
    assert all(manager.blocks[b].hash == -1 for b in cached)
    assert [manager.blocks[b].token_ids for b in cached] == [[], []]

    # The general coherence invariant: every surviving entry points at the block
    # that actually owns that hash (no dangling / hijacked ownership).
    for block_hash, block_id in manager.hash_to_block_id.items():
        assert manager.blocks[block_id].hash == block_hash


def test_recycled_stale_block_keeps_live_entry_for_reassigned_hash():
    """A recycled block must not delete an index entry that another block owns.

    Two *identical* prompts are allocated before either is hashed, so both hold
    the same token blocks under different block ids.  Hashing them registers the
    same two hashes twice and the second registration wins: the index points at
    the second prompt's blocks while the first prompt's blocks keep the same
    ``hash`` values in their (private, not-yet-recycled) block objects.

    Deallocating the first prompt leaves its blocks cached *and* still carrying
    those hashes; recycling them for unrelated tokens then calls
    ``_allocate_block``.  The ownership conjunct is what keeps the live entry
    alive here: the recycled block's hash is in the index, but the index belongs
    to the second prompt's block, so deleting it would be wrong -- the block is
    only a stale holder of a hash it no longer owns.

    Dropping the conjunct deletes the entry unconditionally, silently
    invalidating the second prompt's cached prefix: the assertion below sees
    ``[None, None]`` instead of the second prompt's block ids, and a repeat of
    the identical prompt can no longer share it.
    """
    manager = BlockManager(num_blocks=4, block_size=BLOCK, enable_prefix_caching=True)

    # 8 tokens -> 2 full blocks per prompt; 4 blocks hold both prompts exactly.
    prompt = list(range(1, 9))
    first = make_seq(prompt)
    assert manager.can_allocate(first) == 0
    manager.allocate(first, 0)

    second = make_seq(prompt)  # identical prompt, allocated before any hashing
    assert manager.can_allocate(second) == 0
    manager.allocate(second, 0)

    first_blocks = list(first.block_table)
    second_blocks = list(second.block_table)
    assert len(first_blocks) == len(second_blocks) == 2
    assert set(first_blocks).isdisjoint(second_blocks)
    assert manager.num_free_blocks == 0

    # Hash both: the later registration (the second prompt) owns the index.
    for seq in (first, second):
        seq.num_cached_tokens = 0
        seq.num_scheduled_tokens = len(seq)
        manager.hash_blocks(seq)

    hashes = [manager.blocks[b].hash for b in second_blocks]
    assert all(h != -1 for h in hashes)
    assert [manager.hash_to_block_id[h] for h in hashes] == second_blocks
    # The first prompt's blocks still carry the same (now foreign) hashes.
    assert [manager.blocks[b].hash for b in first_blocks] == hashes

    # Free the first prompt: its blocks stay cached and keep their stale hashes.
    manager.deallocate(first)
    assert manager.num_free_blocks == 2
    assert [manager.blocks[b].hash for b in first_blocks] == hashes

    # Recycle exactly those blocks for unrelated tokens.
    decoy = make_seq(list(range(20, 28)))  # 8 tokens -> 2 blocks
    assert manager.can_allocate(decoy) == 0
    manager.allocate(decoy, 0)
    assert set(first_blocks) <= set(decoy.block_table)
    assert manager.num_free_blocks == 0

    # The stale holders must not have retracted the live entries: the second
    # prompt's blocks still own their hashes.
    assert [manager.hash_to_block_id.get(h) for h in hashes] == second_blocks
    assert all(manager.blocks[b].hash == h for b, h in zip(second_blocks, hashes))


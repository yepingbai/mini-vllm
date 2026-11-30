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

"""Paged KV-cache block allocator with hash based prefix caching."""

from collections import deque

import numpy as np

from mini_vllm.engine.sequence import Sequence

try:  # fast path
    import xxhash

    def _hash(prefix: int, token_bytes: bytes) -> int:
        h = xxhash.xxh64()
        if prefix != -1:
            h.update(prefix.to_bytes(8, "little", signed=False))
        h.update(token_bytes)
        return h.intdigest()

except ImportError:  # pragma: no cover - xxhash is a declared dependency
    import hashlib

    def _hash(prefix: int, token_bytes: bytes) -> int:
        h = hashlib.sha1()
        if prefix != -1:
            h.update(prefix.to_bytes(8, "little"))
        h.update(token_bytes)
        return int.from_bytes(h.digest()[:8], "little")


class Block:
    __slots__ = ("block_id", "ref_count", "hash", "token_ids")

    def __init__(self, block_id: int):
        self.block_id = block_id
        self.ref_count = 0
        self.hash = -1
        self.token_ids: list[int] = []

    def update(self, block_hash: int, token_ids: list[int]) -> None:
        self.hash = block_hash
        self.token_ids = token_ids

    def reset(self) -> None:
        self.ref_count = 1
        self.hash = -1
        self.token_ids = []


class BlockManager:
    """Owns all KV blocks: allocation, reference counting and prefix reuse."""

    def __init__(self, num_blocks: int, block_size: int, enable_prefix_caching: bool = True):
        self.block_size = block_size
        self.enable_prefix_caching = enable_prefix_caching
        self.blocks: list[Block] = [Block(i) for i in range(num_blocks)]
        self.hash_to_block_id: dict[int, int] = {}
        self.free_block_ids: deque[int] = deque(range(num_blocks))
        self.used_block_ids: set[int] = set()

    # ------------------------------------------------------------------ helpers
    @classmethod
    def compute_hash(cls, token_ids: list[int], prefix: int = -1) -> int:
        return _hash(prefix, np.asarray(token_ids, dtype=np.int64).tobytes())

    @property
    def num_total_blocks(self) -> int:
        return len(self.blocks)

    @property
    def num_free_blocks(self) -> int:
        return len(self.free_block_ids)

    @property
    def kv_cache_usage(self) -> float:
        return 1.0 - len(self.free_block_ids) / len(self.blocks)

    def _retract_hash(self, block: Block) -> None:
        """Drop ``block``'s prefix hash, unless another *live* block holds it.

        ``hash_to_block_id`` keeps one entry per prefix hash, so when two
        identical prompts are resident the later registration owns the entry.
        Recycling the owner therefore does not mean the prefix is gone: a live
        twin may still hold the same tokens under the same hash, and deleting
        the entry would make ``can_allocate`` report the prefix as uncached --
        which shows up as a spurious "KV cache is too small" refusal for a
        request whose whole prefix is already resident.  Hand the entry to a
        surviving holder first; drop it only when the last one is recycled.
        """
        if block.hash == -1 or self.hash_to_block_id.get(block.hash) != block.block_id:
            return
        for other in self.blocks:
            if other is not block and other.hash == block.hash and other.ref_count > 0:
                self.hash_to_block_id[block.hash] = other.block_id
                return
        del self.hash_to_block_id[block.hash]

    def _allocate_block(self) -> int:
        block_id = self.free_block_ids.popleft()
        block = self.blocks[block_id]
        assert block.ref_count == 0
        self._retract_hash(block)
        block.reset()
        self.used_block_ids.add(block_id)
        return block_id

    def _deallocate_block(self, block_id: int) -> None:
        assert self.blocks[block_id].ref_count == 0
        self.used_block_ids.discard(block_id)
        self.free_block_ids.append(block_id)

    # --------------------------------------------------------------- scheduling
    def can_allocate(self, seq: Sequence) -> int:
        """Return how many leading blocks can be shared, or -1 if it cannot fit."""
        if not self.enable_prefix_caching:
            return 0 if len(self.free_block_ids) >= seq.num_blocks else -1

        h = -1
        num_cached_blocks = 0
        num_new_blocks = seq.num_blocks
        # The last block is never shared: it may still be partially filled.
        for i in range(seq.num_blocks - 1):
            token_ids = seq.block(i)
            h = self.compute_hash(token_ids, h)
            block_id = self.hash_to_block_id.get(h, -1)
            if block_id == -1 or self.blocks[block_id].token_ids != token_ids:
                break
            num_cached_blocks += 1
            if block_id in self.used_block_ids:
                num_new_blocks -= 1
        if len(self.free_block_ids) < num_new_blocks:
            return -1
        return num_cached_blocks

    def allocate(self, seq: Sequence, num_cached_blocks: int) -> None:
        assert not seq.block_table
        h = -1
        for i in range(num_cached_blocks):
            token_ids = seq.block(i)
            h = self.compute_hash(token_ids, h)
            block_id = self.hash_to_block_id[h]
            block = self.blocks[block_id]
            if block_id in self.used_block_ids:
                block.ref_count += 1
            else:  # cached but evicted from the used set
                block.ref_count = 1
                self.free_block_ids.remove(block_id)
                self.used_block_ids.add(block_id)
            seq.block_table.append(block_id)
        for _ in range(num_cached_blocks, seq.num_blocks):
            seq.block_table.append(self._allocate_block())
        seq.num_cached_tokens = num_cached_blocks * self.block_size

    def deallocate(self, seq: Sequence) -> None:
        for block_id in reversed(seq.block_table):
            block = self.blocks[block_id]
            block.ref_count -= 1
            if block.ref_count == 0:
                self._deallocate_block(block_id)
        seq.num_cached_tokens = 0
        seq.block_table.clear()

    def _needs_new_block(self, seq: Sequence) -> bool:
        # A decode step writes the token at index ``len(seq) - 1``, so a new
        # block is needed exactly when that index opens a block.  Deriving it
        # from the block table rather than ``len(seq) % block_size == 1`` also
        # covers ``block_size == 1``, where the modulo is never 1 and the table
        # would freeze at the prompt length (IndexError in hash_blocks with
        # prefix caching on, silent KV overwrites with it off).
        return len(seq.block_table) < (len(seq) - 1) // self.block_size + 1

    def can_append(self, seq: Sequence) -> bool:
        return len(self.free_block_ids) >= self._needs_new_block(seq)

    def may_append(self, seq: Sequence) -> None:
        if self._needs_new_block(seq):
            seq.block_table.append(self._allocate_block())

    def hash_blocks(self, seq: Sequence) -> None:
        """Register newly completed blocks so later requests can share them."""
        if not self.enable_prefix_caching:
            return
        start = seq.num_cached_tokens // self.block_size
        end = (seq.num_cached_tokens + seq.num_scheduled_tokens) // self.block_size
        if start == end:
            return
        h = self.blocks[seq.block_table[start - 1]].hash if start > 0 else -1
        for i in range(start, end):
            block = self.blocks[seq.block_table[i]]
            token_ids = seq.block(i)
            h = self.compute_hash(token_ids, h)
            block.update(h, token_ids)
            self.hash_to_block_id[h] = block.block_id

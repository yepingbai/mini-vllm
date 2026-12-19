"""Pin which sequence the decode pass evicts when the KV cache is full.

``Scheduler._schedule`` (step 2, decode) pops the head of ``self.running`` and,
while that head cannot append a block, evicts ``self.running.pop()`` -- the
*tail* of the running queue -- so the request the scheduler is trying to serve
keeps its KV and stays in flight.  Before this test only the other branch
(``self.preempt(seq)``, for a single running sequence) was exercised.
"""

from types import SimpleNamespace

from mini_vllm.engine.scheduler import Scheduler
from mini_vllm.engine.sequence import Sequence, SequenceStatus
from mini_vllm.sampling_params import SamplingParams


def make_scheduler(**overrides):
    values = dict(
        max_num_seqs=4,
        max_num_batched_tokens=16,
        max_model_len=128,
        eos=1,
        kvcache_block_size=2,
        num_kvcache_blocks=6,
        enable_prefix_caching=False,
    )
    values.update(overrides)
    config = SimpleNamespace(**values)
    Sequence.set_block_size(config.kvcache_block_size)
    return Scheduler(config)


def add(scheduler, token_ids):
    seq = Sequence(token_ids, SamplingParams(ignore_eos=True, max_tokens=8))
    scheduler.add(seq)
    return seq


def test_kv_exhaustion_evicts_the_running_tail_not_the_requesting_head():
    # 6 blocks x 2 tokens hold exactly three 3-token prompts (2 blocks each), so
    # the KV cache is full from the moment decode starts.
    scheduler = make_scheduler()
    a = add(scheduler, [1, 2, 3])
    b = add(scheduler, [4, 5, 6])
    c = add(scheduler, [7, 8, 9])

    prefilled, is_prefill = scheduler.schedule()
    assert is_prefill is True
    assert prefilled == [a, b, c]
    scheduler.postprocess(prefilled, [11, 11, 11], is_prefill=True)
    assert list(scheduler.running) == [a, b, c]
    assert scheduler.block_manager.num_free_blocks == 0
    a_blocks = list(a.block_table)

    # len 4 == block boundary + 1: one more token still fits in each last block,
    # so the whole batch decodes once and every sequence reaches len 5.
    decoded, is_prefill = scheduler.schedule()
    assert is_prefill is False
    assert decoded == [a, b, c]
    scheduler.postprocess(decoded, [11, 11, 11], is_prefill=False)
    assert [len(seq) for seq in (a, b, c)] == [5, 5, 5]
    assert scheduler.block_manager.num_free_blocks == 0

    # Decode again: every request now starts a new block but no block is free.
    # `a` is the head that needs the block, `c` is the running tail.
    scheduled, is_prefill = scheduler.schedule()
    assert is_prefill is False
    assert scheduled == [a, b]

    # The tail is the eviction victim -- not `a`, the sequence being served.
    assert c.status == SequenceStatus.WAITING
    assert scheduler.num_preemptions == 1
    assert c.block_table == []
    assert c.num_cached_tokens == 0
    # preempt() requeues at the head of the waiting queue, tokens are kept.
    assert list(scheduler.waiting) == [c]
    assert len(c.token_ids) == 5

    # The head keeps the blocks it already owned (they are appended to, not
    # dropped), stays RUNNING and is never forced through a re-prefill.
    assert a.status == SequenceStatus.RUNNING
    assert a.block_table[:2] == a_blocks
    assert len(a.block_table) == 3
    assert a not in scheduler.waiting
    assert b.status == SequenceStatus.RUNNING
    assert list(scheduler.running) == [a, b]

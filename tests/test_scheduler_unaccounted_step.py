"""A scheduled-but-unaccounted step must not turn a prefill into a decode.

``Scheduler.schedule`` hands out work by setting ``seq.num_scheduled_tokens``;
the token only becomes *cached* in ``postprocess``.  If the step never reaches
``postprocess`` -- the forward raised, or the caller abandoned it -- the
sequence stays in ``running`` with the full prompt counted as scheduled and
``num_cached_tokens`` still 0.  The next ``_schedule`` then skips the prefill
branch (it only reads ``waiting``) and steps the sequence as a one-token decode:
no prompt block is hashed, one KV row is written, and ``num_tokens`` advances
past what exists.  A reused ``LLM`` then decodes from uninitialized KV, for the
rest of the process.

The waiting half of the same failure heals itself (the head is still queued and
the prefill pass recomputes ``num_tokens - num_cached_tokens``); these tests pin
the running half and the repair.
"""

from types import SimpleNamespace

from mini_vllm.engine.scheduler import Scheduler
from mini_vllm.engine.sequence import Sequence, SequenceStatus
from mini_vllm.sampling_params import SamplingParams


def make_scheduler(**overrides):
    values = dict(
        max_num_seqs=4,
        max_num_batched_tokens=16,
        max_model_len=64,
        eos=1,
        kvcache_block_size=4,
        num_kvcache_blocks=8,
        enable_prefix_caching=True,
    )
    values.update(overrides)
    config = SimpleNamespace(**values)
    Sequence.set_block_size(config.kvcache_block_size)
    return Scheduler(config)


def add(scheduler, token_ids):
    seq = Sequence(token_ids, SamplingParams(ignore_eos=True, max_tokens=16))
    scheduler.add(seq)
    return seq


def test_a_dropped_prefill_is_reprefilled_not_decoded():
    """The forward raised: 10 tokens were handed out and none was cached."""
    scheduler = make_scheduler()
    seq = add(scheduler, list(range(1, 11)))

    first, is_prefill = scheduler.schedule()
    assert (first, is_prefill) == ([seq], True)
    # The step is dropped: postprocess() is never called.

    assert (seq.num_scheduled_tokens, seq.num_cached_tokens, len(seq.block_table)) == (10, 0, 3)

    again, is_prefill2 = scheduler.schedule()
    assert is_prefill2 is True, "a prompt with zero cached tokens must be prefilled"
    assert again == [seq]
    assert seq.num_scheduled_tokens == 10
    assert seq.num_cached_tokens == 0
    # And the requeue is real: the sequence is back in flight as a prefill.
    assert seq.is_prefill is True
    assert list(scheduler.waiting) == []
    assert list(scheduler.running) == [seq]


def test_a_dropped_decode_is_reprefilled_from_the_cached_prefix():
    """One accounted prefill, then a dropped decode step (10 cached, 11 tokens)."""
    scheduler = make_scheduler()
    seq = add(scheduler, list(range(1, 11)))

    prefill, is_prefill = scheduler.schedule()
    assert is_prefill is True
    scheduler.postprocess(prefill, [5], is_prefill)
    assert seq.num_cached_tokens == 10

    decode, is_prefill = scheduler.schedule()
    assert (decode, is_prefill) == ([seq], False)
    # Dropped again, so the one decoded token never landed.
    assert seq.num_scheduled_tokens == 1

    again, is_prefill2 = scheduler.schedule()
    assert is_prefill2 is True, "a decode that never landed must be redone as a prefill"
    assert again == [seq]
    # deallocate() drops the cache bookkeeping and the re-admission then matches
    # the prompt blocks that were already hashed, so this replays the 3 tokens
    # that are not in the index instead of decoding from a KV row that is not
    # there.  Nothing is lost: `num_scheduled_tokens` covers the whole tail.
    assert seq.num_cached_tokens == 8
    assert seq.num_scheduled_tokens == 3
    assert seq.num_tokens == 11
    assert list(scheduler.waiting) == []


def test_the_normal_path_still_decodes_one_token_and_hashes_the_prompt():
    """Control: nothing is requeued when every step is accounted for."""
    scheduler = make_scheduler()
    seq = add(scheduler, list(range(1, 11)))

    prefill, is_prefill = scheduler.schedule()
    assert is_prefill is True
    scheduler.postprocess(prefill, [5], is_prefill)
    assert seq.num_scheduled_tokens == 0
    assert len(scheduler.block_manager.hash_to_block_id) >= 1

    decode, is_prefill = scheduler.schedule()
    assert (decode, is_prefill) == ([seq], False)
    assert seq.num_scheduled_tokens == 1
    scheduler.postprocess(decode, [6], is_prefill)
    assert seq.num_cached_tokens == 11
    assert seq.num_scheduled_tokens == 0
    assert scheduler.running.count(seq) == 1

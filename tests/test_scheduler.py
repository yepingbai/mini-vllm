from types import SimpleNamespace

import pytest

from mini_vllm.engine.scheduler import Scheduler
from mini_vllm.engine.sequence import Sequence, SequenceStatus
from mini_vllm.sampling_params import SamplingParams


def make_config(**overrides):
    values = dict(
        max_num_seqs=4,
        max_num_batched_tokens=16,
        max_model_len=128,
        eos=1,
        kvcache_block_size=4,
        num_kvcache_blocks=32,
        enable_prefix_caching=False,
    )
    values.update(overrides)
    return SimpleNamespace(**values)


def make_scheduler(**overrides):
    config = make_config(**overrides)
    Sequence.set_block_size(config.kvcache_block_size)
    return Scheduler(config), config


def add(scheduler, token_ids, **params):
    seq = Sequence(token_ids, SamplingParams(ignore_eos=True, **params))
    scheduler.add(seq)
    return seq


def finish_prefill(scheduler, seq, token_id=7):
    """Run the token accounting for one scheduled step without a model."""
    scheduler.postprocess([seq], [token_id], is_prefill=True)


def test_full_prompt_prefill_enters_running():
    scheduler, _ = make_scheduler()
    seq = add(scheduler, [1, 2, 3, 4, 5])

    seqs, is_prefill = scheduler.schedule()
    assert seqs == [seq]
    assert is_prefill is True
    assert seq.num_scheduled_tokens == 5
    assert seq.status == SequenceStatus.RUNNING
    assert list(scheduler.waiting) == []
    assert list(scheduler.running) == [seq]

    finish_prefill(scheduler, seq)
    assert list(scheduler.running) == [seq]
    assert not scheduler.waiting


def test_chunked_prefill_respects_token_budget():
    scheduler, _ = make_scheduler(max_num_batched_tokens=5)
    seq = add(scheduler, list(range(3, 15)))  # 12 tokens

    chunks = []
    for _ in range(10):
        seqs, is_prefill = scheduler.schedule()
        assert is_prefill is True
        assert seqs == [seq]
        chunks.append(seq.num_scheduled_tokens)
        finish_prefill(scheduler, seq)
        if seq.status == SequenceStatus.RUNNING:
            break

    assert chunks == [5, 5, 2]
    assert sum(chunks) == 12


def test_chunked_prefill_shares_budget_between_requests():
    scheduler, _ = make_scheduler(max_num_batched_tokens=6)
    small = add(scheduler, [1, 2, 3])
    big = add(scheduler, list(range(3, 20)))  # 17 tokens

    # Only the head of the queue may be chunked, so `big` waits for the next step.
    seqs, _ = scheduler.schedule()
    assert seqs == [small]
    assert small.num_scheduled_tokens == 3
    finish_prefill(scheduler, small, 9)

    # Now `big` is the head and gets the whole budget.
    seqs, _ = scheduler.schedule()
    assert seqs == [big]
    assert big.num_scheduled_tokens == 6


def test_decode_step_yields_one_token_per_sequence():
    scheduler, _ = make_scheduler()
    a = add(scheduler, [1, 2, 3])
    b = add(scheduler, [4, 5, 6, 7])
    for seq in scheduler.schedule()[0]:
        finish_prefill(scheduler, seq, 9)

    seqs, is_prefill = scheduler.schedule()
    assert is_prefill is False
    assert seqs == [a, b]
    assert all(seq.num_scheduled_tokens == 1 for seq in seqs)
    assert all(not seq.is_prefill for seq in seqs)


def test_max_num_seqs_caps_the_batch():
    scheduler, _ = make_scheduler(max_num_seqs=2, max_num_batched_tokens=64)
    seqs = [add(scheduler, [1, 2]) for _ in range(4)]

    scheduled, _ = scheduler.schedule()
    assert len(scheduled) == 2
    assert scheduled == seqs[:2]
    assert len(scheduler.waiting) == 2


def test_max_num_seqs_counts_resident_running():
    # Requests arriving after others are already decoding must not push the
    # running set past the cap: scheduled_seqs is local to one schedule() call,
    # so the resident sequences have to be charged too.
    scheduler, _ = make_scheduler(max_num_seqs=2, max_num_batched_tokens=64)
    a = add(scheduler, [1, 2], max_tokens=2)
    b = add(scheduler, [3, 4], max_tokens=2)
    for seq in scheduler.schedule()[0]:
        finish_prefill(scheduler, seq, 9)
    assert list(scheduler.running) == [a, b]

    c = add(scheduler, [5, 6])
    d = add(scheduler, [7, 8])

    scheduled, is_prefill = scheduler.schedule()
    assert is_prefill is False
    assert scheduled == [a, b]
    assert len(scheduler.running) == 2  # was 4 before the cap counted residents
    assert list(scheduler.waiting) == [c, d]

    # Both residents hit their length limit, freeing their slots: the next step
    # admits the newcomers -- exactly one capful of them -- and nothing more.
    for seq in scheduled:
        scheduler.postprocess([seq], [9], is_prefill=False)
    assert a.is_finished and b.is_finished

    scheduled, is_prefill = scheduler.schedule()
    assert is_prefill is True
    assert scheduled == [c, d]
    assert list(scheduler.waiting) == []


def test_chunked_prefill_head_is_charged_against_max_num_seqs():
    # A head that only got a chunk of its prompt stays in waiting, but it has
    # already been admitted for this step and must occupy a slot.
    scheduler, _ = make_scheduler(max_num_seqs=1, max_num_batched_tokens=8)
    long_seq = add(scheduler, list(range(3, 15)))  # 12 tokens
    short = add(scheduler, [1, 2, 3])

    scheduled, is_prefill = scheduler.schedule()
    assert is_prefill is True
    assert scheduled == [long_seq]
    assert long_seq.num_scheduled_tokens == 8
    assert list(scheduler.waiting) == [long_seq, short]
    assert list(scheduler.running) == []
    scheduler.postprocess([long_seq], [7], is_prefill=True)

    # Final chunk completes the prefill; short still may not be admitted.
    scheduled, is_prefill = scheduler.schedule()
    assert scheduled == [long_seq]
    assert list(scheduler.running) == [long_seq]
    assert list(scheduler.waiting) == [short]
    scheduler.postprocess([long_seq], [7], is_prefill=True)

    # The cap is full, so the prefill pass admits nothing and the step decodes
    # instead of letting a waiting request starve the resident one.
    scheduled, is_prefill = scheduler.schedule()
    assert is_prefill is False
    assert scheduled == [long_seq]
    assert list(scheduler.waiting) == [short]


def test_length_limit_finishes_after_max_tokens():
    scheduler, _ = make_scheduler()
    seq = add(scheduler, [1, 2, 3], max_tokens=2)
    finish_prefill(scheduler, seq)

    outputs = []
    for _ in range(5):
        scheduled, _ = scheduler.schedule()
        if not scheduled:
            break
        outputs.extend(scheduler.postprocess(scheduled, [9] * len(scheduled), is_prefill=False))
        if seq.is_finished:
            break

    assert seq.num_completion_tokens == 2
    assert seq.finish_reason == "length"
    assert [o.finished for o in outputs] == [False, True]
    assert scheduler.is_finished()


def test_eos_stops_generation():
    scheduler, _ = make_scheduler(eos=1)
    seq = Sequence([2, 3, 4], SamplingParams(max_tokens=8))
    scheduler.add(seq)
    finish_prefill(scheduler, seq)

    scheduled, _ = scheduler.schedule()
    output = scheduler.postprocess(scheduled, [1], is_prefill=False)[0]
    assert output.finished
    assert output.finish_reason == "stop"
    assert seq.completion_token_ids == [1]


def test_ignore_eos_keeps_going():
    scheduler, _ = make_scheduler(eos=1)
    seq = Sequence([2, 3, 4], SamplingParams(max_tokens=8, ignore_eos=True))
    scheduler.add(seq)
    finish_prefill(scheduler, seq)
    scheduled, _ = scheduler.schedule()
    output = scheduler.postprocess(scheduled, [1], is_prefill=False)[0]
    assert not output.finished


def test_stop_token_ids_stop_generation():
    scheduler, _ = make_scheduler()
    seq = Sequence([2, 3, 4], SamplingParams(max_tokens=8, ignore_eos=True, stop_token_ids=[42]))
    scheduler.add(seq)
    finish_prefill(scheduler, seq)
    scheduled, _ = scheduler.schedule()
    output = scheduler.postprocess(scheduled, [42], is_prefill=False)[0]
    assert output.finish_reason == "stop"


def test_min_tokens_delays_eos():
    scheduler, _ = make_scheduler(eos=1)
    seq = Sequence([2, 3, 4], SamplingParams(max_tokens=8, min_tokens=2))
    scheduler.add(seq)
    finish_prefill(scheduler, seq)

    first = scheduler.schedule()[0]
    assert not scheduler.postprocess(first, [1], is_prefill=False)[0].finished
    second = scheduler.schedule()[0]
    assert scheduler.postprocess(second, [1], is_prefill=False)[0].finished


def test_abort_releases_blocks():
    scheduler, _ = make_scheduler()
    seq = add(scheduler, [1, 2, 3, 4, 5])
    scheduler.schedule()
    finish_prefill(scheduler, seq)
    assert scheduler.block_manager.num_free_blocks == 30

    scheduler.abort(seq)
    assert seq.is_finished
    assert seq.finish_reason == "abort"
    assert scheduler.block_manager.num_free_blocks == 32
    assert scheduler.is_finished()


def decode_step(scheduler, token_id=12):
    """Run one decode step through the scheduler and return the scheduled seqs."""
    scheduled, is_prefill = scheduler.schedule()
    assert is_prefill is False
    scheduler.postprocess(scheduled, [token_id] * len(scheduled), is_prefill=False)
    return scheduled


def test_preemption_when_kv_cache_runs_out():
    # 5 blocks x 2 tokens: two 3-token prompts fit, but the second decode step
    # needs a fresh block for both of them and only one is left.
    scheduler, _ = make_scheduler(num_kvcache_blocks=5, kvcache_block_size=2, max_num_batched_tokens=8)
    a = add(scheduler, [1, 2, 3])
    b = add(scheduler, [4, 5, 6])

    scheduled, is_prefill = scheduler.schedule()
    assert is_prefill is True
    assert scheduled == [a, b]
    for seq in scheduled:
        finish_prefill(scheduler, seq, 11)
    assert scheduler.block_manager.num_free_blocks == 1

    # len 4: the last block still has room, so both sequences decode.
    assert decode_step(scheduler) == [a, b]

    # len 5 starts a new block: `a` takes the last free block, `b` is preempted.
    assert decode_step(scheduler) == [a]
    assert b.status == SequenceStatus.WAITING
    assert b.block_table == []
    assert b in scheduler.waiting
    assert b.num_cached_tokens == 0
    assert a.num_completion_tokens == 3


def test_preempted_sequence_is_re_prefilled():
    scheduler, _ = make_scheduler(num_kvcache_blocks=8, kvcache_block_size=4)
    seq = add(scheduler, [1, 2, 3, 4, 5, 6])
    scheduler.schedule()
    finish_prefill(scheduler, seq)
    assert seq.status == SequenceStatus.RUNNING
    assert len(seq.block_table) == 2

    scheduler.preempt(seq)
    # Generated tokens survive, KV blocks do not.
    assert seq.num_completion_tokens == 1
    assert seq.block_table == []
    assert seq.num_cached_tokens == 0
    assert seq.is_prefill is True
    assert seq.status == SequenceStatus.WAITING
    assert seq in scheduler.waiting
    assert scheduler.block_manager.num_free_blocks == 8

    scheduled, is_prefill = scheduler.schedule()
    assert is_prefill is True
    assert scheduled == [seq]
    assert seq.num_scheduled_tokens == seq.num_tokens
    assert len(seq.block_table) == seq.num_blocks


def test_too_small_kv_cache_raises_helpful_error():
    scheduler, _ = make_scheduler(num_kvcache_blocks=2, kvcache_block_size=2, max_num_batched_tokens=8)
    add(scheduler, list(range(3, 20)))  # 17 tokens -> 9 blocks needed

    with pytest.raises(RuntimeError, match="KV cache is too small") as excinfo:
        scheduler.schedule()
    # The message must describe the pool, not the transient free count: the
    # preempted sequence's blocks are all free again when this fires, so a free
    # count would read as if the sequence fits.
    message = str(excinfo.value)
    assert "2 total blocks x 2 tokens" in message
    assert "needs 9 blocks" in message
    assert "max_num_seqs" not in message


def test_stats_report_queue_lengths():
    scheduler, _ = make_scheduler()
    add(scheduler, [1, 2, 3])
    stats = scheduler.stats()
    assert stats["waiting"] == 1
    assert stats["running"] == 0
    assert stats["num_kvcache_blocks"] == 32
    assert stats["kv_cache_usage"] == 0.0


def step(scheduler, token_id=7):
    """Run one full engine step without a model: schedule, then account."""
    seqs, is_prefill = scheduler.schedule()
    scheduler.postprocess(seqs, [token_id] * len(seqs), is_prefill)
    return seqs, is_prefill


def test_chunked_prefill_does_not_starve_resident_decoder():
    # A resident decoder plus a long prompt arriving mid-run.  The prefill pass
    # returns on every step while the waiting head is chunked, so without a bound
    # the scheduler never reaches pass 2 and the resident is frozen for as many
    # steps as the prompt has chunks.  ``max_consecutive_prefill_only_steps``
    # caps that run: a chunk-only prefill step may not be followed by another
    # one while a decoder is resident.
    scheduler, _ = make_scheduler(
        num_kvcache_blocks=64,
        kvcache_block_size=4,
        max_num_batched_tokens=4,
        max_num_seqs=4,
    )
    resident = add(scheduler, [1, 2, 3], max_tokens=64)
    seqs, is_prefill = step(scheduler)
    assert seqs == [resident]
    assert is_prefill is True
    assert resident.num_completion_tokens == 1

    scheduler.max_consecutive_prefill_only_steps = 2
    head = add(scheduler, list(range(100, 120)), max_tokens=4)  # 20 tokens

    # Two chunk-only prefill steps are allowed at limit 2 ...
    for expected_cached in (4, 8):
        seqs, is_prefill = step(scheduler)
        assert seqs == [head]
        assert is_prefill is True
        assert head.num_cached_tokens == expected_cached
        assert head.status == SequenceStatus.WAITING
        assert resident.num_completion_tokens == 1

    # ... the third step must decode, not chunk a third time.
    seqs, is_prefill = scheduler.schedule()
    assert is_prefill is False
    assert seqs == [resident]
    assert resident.num_scheduled_tokens == 1
    # A guarded step may not rewind or drop prefill work.
    assert head.num_cached_tokens == 8
    assert scheduler.num_preemptions == 0
    scheduler.postprocess(seqs, [7], is_prefill)
    assert resident.num_completion_tokens == 2

    # Prefill resumes on the next pass and the counter starts over at 1.
    seqs, is_prefill = step(scheduler)
    assert seqs == [head]
    assert is_prefill is True
    assert head.num_cached_tokens == 12
    assert scheduler.num_prefill_only_streak == 1


def test_prefill_streak_resets_when_a_step_is_dropped():
    # A step that never reaches postprocess leaves its token uncached; the streak
    # must be zeroed by _requeue_unaccounted, otherwise the count keeps rising
    # across a lost step and the guard fires against a stale history.
    scheduler, _ = make_scheduler(num_kvcache_blocks=64, max_num_batched_tokens=16)
    resident = add(scheduler, [1, 2, 3, 4], max_tokens=8)
    step(scheduler)
    assert resident.num_completion_tokens == 1

    scheduler.num_prefill_only_streak = 3
    seqs, is_prefill = scheduler.schedule()  # dropped: no postprocess for it
    assert is_prefill is False
    assert seqs == [resident]
    assert resident.num_scheduled_tokens == 1

    seqs, is_prefill = step(scheduler)
    assert seqs == [resident]
    assert is_prefill is True
    # Requeueing drops the KV, so the whole sequence -- the 4 prompt tokens and
    # the 1 token it had already emitted -- is prefilled again: that is the
    # documented cost of the repair, not a bug.
    assert resident.num_cached_tokens == 5
    assert scheduler.num_prefill_only_streak == 0


def test_prefill_streak_guard_yields_to_a_block_starved_resident():
    # A pool that is exactly big enough for both requests: the chunked head takes
    # every remaining block, so the resident's *next* decode would need a block
    # that does not exist.  Decoding it anyway preempts it and the pool can no
    # longer hold the chunked head, so the step raises "KV cache is too small to
    # run a single sequence" and a batch that used to finish is refused.  The
    # guard therefore requires the summed headroom of every resident before it
    # spends the step on decode; this test drives that exact state.
    scheduler, _ = make_scheduler(
        num_kvcache_blocks=6,
        kvcache_block_size=2,
        max_num_batched_tokens=2,
        max_num_seqs=4,
    )
    scheduler.max_consecutive_prefill_only_steps = 1
    resident = add(scheduler, [1, 2, 3], max_tokens=4)

    suppressed = 0
    head = None
    for i in range(40):
        if i == 1:
            head = add(scheduler, list(range(100, 108)), max_tokens=4)  # 8 tokens
        # Did the guard want to decode while the pool could not cover the batch?
        if (
            scheduler.running
            and scheduler.waiting
            and scheduler.num_prefill_only_streak >= scheduler.max_consecutive_prefill_only_steps
        ):
            needed = sum(scheduler.block_manager.blocks_needed(s) for s in scheduler.running)
            if needed > scheduler.block_manager.num_free_blocks:
                suppressed += 1
        seqs, is_prefill = step(scheduler)  # must not raise
        if not scheduler.waiting and not scheduler.running:
            break

    assert suppressed >= 1, "the guard never met a block-starved resident"
    assert resident.status == SequenceStatus.FINISHED
    assert resident.num_completion_tokens == 4
    assert head is not None and head.status == SequenceStatus.FINISHED

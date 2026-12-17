"""``Scheduler.add`` must not make a sequence schedulable twice.

``Scheduler`` maintains one owner per sequence: ``waiting`` or ``running``, never
both and never twice in one queue.  ``preempt``, ``_requeue_unaccounted`` and
``abort`` all detach a sequence before re-queueing it; ``add`` was the only
insertion point that appended without asking whether the scheduler already owns
the sequence.

Re-adding a resident sequence duplicates it.  Measured on HEAD (before this
test's guard), with a 5-token prompt that had completed prefill and was
``RUNNING``:

  after add:            ``waiting`` holds the same object, ``running.count`` == 1
  after one schedule(): ``running.count`` == 2 (a zero-token prefill step that
                        still emits a token)
  after one decode:     the same object is popped twice, ``postprocess`` appends
                        two tokens for one sequence in a single step while only
                        one KV row per position is written -- the exact
                        double-scheduling ``preempt``'s detach comment documents.

This test pins the invariant, not the mechanism: raising or ignoring the
duplicate both pass; double ownership does not.
"""

from types import SimpleNamespace

import pytest

from mini_vllm.engine.scheduler import Scheduler
from mini_vllm.engine.sequence import Sequence
from mini_vllm.sampling_params import SamplingParams


def _scheduler(**overrides):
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
    config = SimpleNamespace(**values)
    Sequence.set_block_size(config.kvcache_block_size)
    return Scheduler(config)


def test_add_must_not_admit_a_running_sequence_a_second_time():
    scheduler = _scheduler()
    seq = Sequence([1, 2, 3, 4, 5], SamplingParams(ignore_eos=True, max_tokens=8))
    scheduler.add(seq)
    scheduled, is_prefill = scheduler.schedule()
    assert scheduled == [seq]
    assert is_prefill is True
    scheduler.postprocess(scheduled, [7], is_prefill=True)

    # One resident sequence, fully prefilled, one token emitted.
    assert list(scheduler.running) == [seq]
    assert list(scheduler.waiting) == []
    assert seq.num_tokens == 6
    assert seq.num_cached_tokens == 5

    # Re-adding a sequence the scheduler already owns is a caller error.  The
    # guard raises; silently ignoring the duplicate would be equally acceptable.
    try:
        scheduler.add(seq)
    except (RuntimeError, ValueError):
        pass

    assert list(scheduler.waiting) == []  # without the guard: [seq]
    assert list(scheduler.running).count(seq) == 1

    # And a normal step must stay one step, one token.
    scheduled, is_prefill = scheduler.schedule()
    assert is_prefill is False
    assert scheduled == [seq]
    assert scheduled.count(seq) == 1
    scheduler.postprocess(scheduled, [9], is_prefill=False)
    assert seq.num_tokens == 7
    assert seq.completion_token_ids == [7, 9]
    assert seq.num_cached_tokens == 6


def test_add_admits_a_fresh_sequence_and_a_requeued_one():
    """The guard must not touch the internal re-queue paths it protects."""
    scheduler = _scheduler()
    first = Sequence([1, 2, 3, 4, 5], SamplingParams(ignore_eos=True, max_tokens=8))
    second = Sequence([6, 7, 8], SamplingParams(ignore_eos=True, max_tokens=8))
    scheduler.add(first)
    scheduler.add(second)
    assert list(scheduler.waiting) == [first, second]

    # preempt detaches and re-queues: it never goes through add(), and the
    # detached sequence is no longer owned when it lands back in waiting.
    scheduled, is_prefill = scheduler.schedule()
    assert is_prefill is True
    scheduler.postprocess(scheduled, [9, 10], is_prefill=True)
    victim = scheduled[0]
    scheduler.preempt(victim)
    assert list(scheduler.running).count(victim) == 0
    assert list(scheduler.waiting).count(victim) == 1
    assert victim.status.name == "WAITING"
    # A preempted sequence is owned again, so a caller re-adding it is refused.
    try:
        scheduler.add(victim)
    except RuntimeError:
        pass
    else:  # pragma: no cover - the guard is the behaviour under test
        raise AssertionError("add() accepted an already-queued sequence")


def test_add_must_not_admit_a_finished_sequence():
    """A final answer stays final: neither an abort nor max_tokens is re-opened.

    Measured on HEAD before this guard: an aborted sequence with one completion
    token, added again, went back to RUNNING with two fresh KV blocks, ran 63
    more steps and ended at 64 completion tokens; a sequence that finished at
    ``max_tokens=3`` emitted a fourth.  ``finish_reason`` was overwritten on the
    way, so the caller's first answer and the final state disagree.
    """
    scheduler = _scheduler()
    seq = Sequence([1, 2, 3, 4, 5], SamplingParams(ignore_eos=True, max_tokens=8))
    scheduler.add(seq)
    scheduled, is_prefill = scheduler.schedule()
    scheduler.postprocess(scheduled, [7], is_prefill=True)
    scheduler.abort(seq)

    assert seq.status.name == "FINISHED"
    assert seq.finish_reason == "abort"
    assert scheduler.block_manager.num_free_blocks == 32  # nothing held by a dead seq
    with pytest.raises(RuntimeError):
        scheduler.add(seq)
    assert list(scheduler.waiting) == []
    assert seq.status.name == "FINISHED"
    assert seq.completion_token_ids == [7]
    assert seq.finish_reason == "abort"

    # The same for a sequence that emptied the budget rather than being aborted.
    done = Sequence([6, 7], SamplingParams(ignore_eos=True, max_tokens=1))
    scheduler.add(done)
    scheduled, is_prefill = scheduler.schedule()
    assert is_prefill is True
    scheduler.postprocess(scheduled, [11], is_prefill=True)
    assert done.status.name == "FINISHED"
    assert done.finish_reason == "length"
    with pytest.raises(RuntimeError):
        scheduler.add(done)
    assert done.completion_token_ids == [11]

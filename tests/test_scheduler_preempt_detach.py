"""``Scheduler.preempt`` must detach a resident sequence before requeueing it.

``preempt`` re-queues the sequence into ``waiting`` and frees its KV blocks, but
until this pin it left the same ``Sequence`` inside ``running``.  A sequence that
was resident when ``preempt`` was called was therefore schedulable twice: the
next prefill pass admitted it from ``waiting`` and appended it to ``running``
again, and the next decode pass popped and scheduled both copies -- one forward
pass per step wrote two tokens for one sequence, while ``postprocess`` (which
zeroes ``num_scheduled_tokens`` on the first zip entry) accounted only one, so
``num_cached_tokens`` permanently trailed ``num_tokens``.

The sibling ``_requeue_unaccounted`` right above ``preempt`` already detaches
before requeueing, and ``abort`` loops over ``(waiting, running)`` removing the
sequence; ``preempt`` was the one requeue path that skipped that step.  The two
engine call sites (``scheduler.py:113`` ``self.running.pop()`` and
``scheduler.py:115`` ``self.running.popleft()``) already hand over a detached
sequence, so the fix is a no-op for them and only repairs the public method.
"""

from types import SimpleNamespace

from mini_vllm.engine.scheduler import Scheduler
from mini_vllm.engine.sequence import Sequence, SequenceStatus
from mini_vllm.sampling_params import SamplingParams


def _scheduler(**overrides):
    values = dict(
        max_num_seqs=4,
        max_num_batched_tokens=16,
        max_model_len=128,
        eos=1,
        kvcache_block_size=8,
        num_kvcache_blocks=16,
        enable_prefix_caching=False,
    )
    values.update(overrides)
    config = SimpleNamespace(**values)
    Sequence.set_block_size(config.kvcache_block_size)
    return Scheduler(config), config


def _prefill(scheduler, seq, token_id=7):
    scheduled, is_prefill = scheduler.schedule()
    assert scheduled == [seq] and is_prefill is True
    scheduler.postprocess(scheduled, [token_id], is_prefill=True)


def test_preempt_detaches_the_sequence_before_requeueing():
    scheduler, _ = _scheduler()
    seq = Sequence([1, 2, 3, 4, 5, 6], SamplingParams(ignore_eos=True, max_tokens=8))
    scheduler.add(seq)
    _prefill(scheduler, seq)

    assert seq.status is SequenceStatus.RUNNING
    assert list(scheduler.running) == [seq]
    assert seq.num_tokens == 7

    scheduler.preempt(seq)

    # The three honest effects of a preemption.
    assert seq.status is SequenceStatus.WAITING
    assert seq.is_prefill is True
    assert seq.num_cached_tokens == 0
    assert seq.block_table == []
    assert list(scheduler.waiting) == [seq]
    assert scheduler.num_preemptions == 1
    # ... and the sequence must no longer be schedulable from `running`.
    assert list(scheduler.running).count(seq) == 0

    # Re-prefill: the sequence must be admitted exactly once.
    scheduled, is_prefill = scheduler.schedule()
    assert is_prefill is True
    assert scheduled == [seq]
    assert list(scheduler.running).count(seq) == 1
    scheduler.postprocess(scheduled, [8], is_prefill=True)
    assert seq.num_tokens == 8

    # One decode step must advance one token, not two.
    scheduled, is_prefill = scheduler.schedule()
    assert is_prefill is False
    assert scheduled.count(seq) == 1
    scheduler.postprocess(scheduled, [9], is_prefill=False)
    assert seq.num_tokens == 9
    assert seq.num_cached_tokens == seq.num_tokens - 1
    assert list(scheduler.running).count(seq) == 1

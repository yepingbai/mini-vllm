"""Retiring a request must also hand its sequence back to the scheduler.

``_finish`` closes one request's bookkeeping, but it deliberately does not call
``abort_request`` -- ``_abort_request`` already does that itself, and the
existing tests pin exactly one abort per client abort.  The two paths that reach
``_finish`` *without* an abort of their own are the ones that strand state:

* ``_fail`` (the engine died) popped the request maps only, so the admitted
  sequence stayed in ``scheduler.running`` with its KV blocks charged.  Every
  later ``generate`` re-raises the fatal error, so the pool never recovers, and
  a crash that costs one block per admitted request drains it for good.
* ``_abort_all`` (a *clean* ``shutdown()``) took the same path, so a normal stop
  leaked too -- not just a crash.

The sequence object is the scheduler's, so the fix has to be in the facade that
retires the request.  These tests assert on scheduler state directly, because
that is where the damage is observable: block_table still charged, block pool
still short, ``is_finished()`` permanently false.
"""

import asyncio

import pytest

from mini_vllm import AsyncLLMEngine
from mini_vllm.engine.sequence import SequenceStatus
from mini_vllm.sampling_params import SamplingParams

pytestmark = pytest.mark.usefixtures("tiny_model")

TIMEOUT = 20.0


def make_engine(tiny_model, **overrides):
    kwargs = dict(
        device="cpu",
        dtype="float32",
        max_model_len=128,
        max_num_seqs=4,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )
    kwargs.update(overrides)
    return AsyncLLMEngine(tiny_model, **kwargs)


def record_admissions(engine):
    """Capture every Sequence the facade admits, from the engine thread.

    Reading ``scheduler.running`` from the event loop thread instead would race
    the worker's own popleft/extend cycle; the admission return value is stable
    and identifies the exact object the scheduler is holding.
    """

    admitted = []
    real_add = engine.engine.add_request

    def add_request(*args, **kwargs):
        seq = real_add(*args, **kwargs)
        admitted.append(seq)
        return seq

    engine.engine.add_request = add_request
    return admitted


async def drain(stream):
    """Collect the remaining chunks of a still-open generate() stream."""
    return [chunk async for chunk in stream]


def crash_on_step(engine, nth=1, message="boom"):
    """Raise from the worker's step loop on its ``nth`` call (1 = next step)."""
    real_step = engine.engine.step
    calls = {"n": 0}

    def step():
        calls["n"] += 1
        if calls["n"] >= nth:
            raise ValueError(message)
        return real_step()

    engine.engine.step = step


def assert_scheduler_released(engine, admitted):
    """Every sequence the pool charged must be back: no queue, no blocks."""
    scheduler = engine.engine.scheduler
    assert [seq.seq_id for seq in scheduler.waiting] == []
    assert [seq.seq_id for seq in scheduler.running] == []
    assert scheduler.is_finished() is True
    assert scheduler.block_manager.num_free_blocks == scheduler.block_manager.num_total_blocks
    assert engine._requests == {}
    assert admitted, "the scenario must actually have admitted a sequence"
    for seq in admitted:
        assert seq.status == SequenceStatus.FINISHED
        assert list(seq.block_table) == []


def test_crash_releases_the_admitted_sequence(tiny_model):
    """A fatal step error must not leave the dead request's KV blocks charged."""
    engine = make_engine(tiny_model)
    admitted = record_admissions(engine)
    try:

        async def scenario():
            # ignore_eos keeps it streaming so the sequence is live when the
            # worker dies: admitted, in ``running`` and holding a block.
            stream = engine.generate("w3 w4 w5", SamplingParams(max_tokens=64, ignore_eos=True))
            first = await asyncio.wait_for(stream.__anext__(), TIMEOUT)
            assert first.outputs[0].text is not None
            crash_on_step(engine)
            with pytest.raises(RuntimeError) as caught:
                async for _ in stream:
                    pass
            assert "boom" in str(caught.value)
            await asyncio.wait_for(engine.shutdown(), TIMEOUT)
            assert_scheduler_released(engine, admitted)

        asyncio.run(scenario())
    finally:
        assert engine.is_fatal() is True


def test_shutdown_releases_the_admitted_sequence(tiny_model):
    """A clean stop is not an error, but it still has to give the blocks back."""
    engine = make_engine(tiny_model)
    admitted = record_admissions(engine)

    async def scenario():
        stream = engine.generate("w3 w4 w5", SamplingParams(max_tokens=64, ignore_eos=True))
        first = await asyncio.wait_for(stream.__anext__(), TIMEOUT)
        assert first.outputs[0].text is not None
        # The client is still reading when the server stops: nobody called
        # abort, so only ``_abort_all`` can retire this sequence.
        await asyncio.wait_for(engine.shutdown(), TIMEOUT)
        rest = await asyncio.wait_for(drain(stream), TIMEOUT)
        assert rest  # the stop still terminates the stream instead of hanging
        assert rest[-1].finished is True
        assert engine.is_fatal() is False
        assert_scheduler_released(engine, admitted)

    asyncio.run(scenario())


def test_crash_during_chunked_prefill_releases_the_queued_sequence(tiny_model):
    """The leak is not decode-only: a partly-prefilled head is charged too.

    ``Scheduler.schedule`` allocates the block table before it knows whether the
    chunk completes, so a sequence can sit in ``waiting`` already holding blocks.
    A crash then strands it there -- the queue looks non-empty forever and the
    block is never freed, which is exactly the shape that drains the pool.
    """
    engine = make_engine(tiny_model, max_num_batched_tokens=4)
    admitted = record_admissions(engine)
    try:

        async def scenario():
            # 6 tokens with a 4-token budget: step 1 emits one 4-token chunk and
            # leaves the sequence queued; step 2 crashes.
            crash_on_step(engine, nth=2)
            with pytest.raises(RuntimeError) as caught:
                async for _ in engine.generate("w3 w4 w5 w6 w7 w8", SamplingParams(max_tokens=4)):
                    pass
            assert "boom" in str(caught.value)
            await asyncio.wait_for(engine.shutdown(), TIMEOUT)
            assert_scheduler_released(engine, admitted)

        asyncio.run(scenario())
    finally:
        assert engine.is_fatal() is True

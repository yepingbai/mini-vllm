"""Liveness of the async facade: a dead step thread must fail, never hang.

The worker thread owns the synchronous engine.  Before this file existed a
single uncaught exception inside ``LLMEngine.step`` killed that thread while
every later ``generate()`` happily queued a request into a queue nobody drained
and then awaited a future nobody would ever resolve -- the server looked alive
and every client hung forever.  These tests pin the fail-fast contract.
"""

import asyncio

import pytest

from mini_vllm import AsyncLLMEngine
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


def crash_engine(engine, message="boom"):
    """Make the next engine step raise, as an unrecoverable kernel bug would."""

    def explode():
        raise ValueError(message)

    engine.engine.step = explode


async def collect(engine, prompt="w3 w4", **params):
    """Drain one generate() call to completion."""
    out = []
    async for chunk in engine.generate(prompt, SamplingParams(**params)):
        out.append(chunk)
    return out


async def wait_for_fatal(engine, expected, deadline=5.0):
    """Poll until the worker thread has recorded its fatal error."""
    step = 0.01
    waited = 0.0
    while waited < deadline:
        if engine.is_fatal():
            assert expected in str(engine.fatal_error)
            return
        await asyncio.sleep(step)
        waited += step
    raise AssertionError("the engine never recorded a fatal error")


def test_step_crash_makes_later_generate_raise(tiny_model):
    engine = make_engine(tiny_model)
    try:
        crash_engine(engine)

        async def scenario():
            # The request that triggers the crash must raise, not hang.
            with pytest.raises(RuntimeError) as caught:
                await asyncio.wait_for(collect(engine, max_tokens=4), TIMEOUT)
            assert "boom" in str(caught.value)
            await wait_for_fatal(engine, "boom")

            # Every later request fails immediately instead of queueing forever.
            with pytest.raises(RuntimeError) as later:
                await asyncio.wait_for(collect(engine, max_tokens=4), TIMEOUT)
            assert "boom" in str(later.value)

        asyncio.run(scenario())
    finally:
        asyncio.run(engine.shutdown())


def test_inflight_request_gets_error_on_crash(tiny_model):
    """A request already streaming when the thread dies is failed, not stranded."""
    engine = make_engine(tiny_model)
    try:
        async def scenario():
            # ignore_eos keeps it streaming so the crash lands mid-request.
            stream = engine.generate("w3 w4 w5", SamplingParams(max_tokens=64, ignore_eos=True))
            first = await asyncio.wait_for(stream.__anext__(), TIMEOUT)
            assert first.outputs[0].text is not None
            crash_engine(engine)
            with pytest.raises(RuntimeError) as caught:
                async for _ in stream:
                    pass
            assert "boom" in str(caught.value)
            await wait_for_fatal(engine, "boom")

        asyncio.run(scenario())
    finally:
        asyncio.run(engine.shutdown())


def test_abort_after_crash_raises(tiny_model):
    engine = make_engine(tiny_model)
    try:
        crash_engine(engine)

        async def scenario():
            with pytest.raises(RuntimeError):
                await asyncio.wait_for(collect(engine, max_tokens=4), TIMEOUT)
            await wait_for_fatal(engine, "boom")
            with pytest.raises(RuntimeError) as caught:
                await engine.abort("req-does-not-exist")
            assert "boom" in str(caught.value)

        asyncio.run(scenario())
    finally:
        asyncio.run(engine.shutdown())


def test_clean_shutdown_is_not_fatal(tiny_model):
    engine = make_engine(tiny_model)

    async def scenario():
        out = await asyncio.wait_for(collect(engine, max_tokens=2), TIMEOUT)
        assert out
        await asyncio.wait_for(engine.shutdown(), TIMEOUT)
        assert engine.is_fatal() is False
        assert engine.fatal_error is None
        assert engine.engine._exited is True

    asyncio.run(scenario())


def test_request_error_is_not_fatal(tiny_model):
    """A rejected prompt is a per-request error and must leave the engine usable."""
    engine = make_engine(tiny_model)
    try:
        async def scenario():
            too_long = "w3 " * 200
            with pytest.raises(ValueError):
                await asyncio.wait_for(collect(engine, too_long, max_tokens=2), TIMEOUT)
            assert engine.is_fatal() is False
            out = await asyncio.wait_for(collect(engine, max_tokens=2), TIMEOUT)
            assert out[-1].finished is True

        asyncio.run(scenario())
    finally:
        asyncio.run(engine.shutdown())


async def wait_idle(engine, deadline=5.0):
    """Poll until the worker thread has no live sequence left."""
    step = 0.01
    waited = 0.0
    while waited < deadline:
        if engine.engine.is_finished():
            return
        await asyncio.sleep(step)
        waited += step
    raise AssertionError("the engine never went idle")


def test_client_disconnect_aborts_sequence(tiny_model):
    """A dropped stream must abort its sequence, not let it run to max_tokens.

    ``generate``'s finally used to pop the ``_ActiveRequest`` right after
    queueing ``("abort", request_id)``, so the engine thread's ``_abort_request``
    found no state and returned -- the sequence kept decoding to the cap while
    holding its KV blocks, and ``_seq_to_request`` never dropped the entry.
    """
    from mini_vllm.engine.sequence import SequenceStatus

    engine = make_engine(tiny_model)
    try:
        async def scenario():
            stream = engine.generate("w3 w4 w5", SamplingParams(max_tokens=64, ignore_eos=True), "disc-1")
            await asyncio.wait_for(stream.__anext__(), TIMEOUT)
            for _ in range(500):
                if "disc-1" in engine._requests:
                    break
                await asyncio.sleep(0.01)
            seq = engine._requests["disc-1"].seq
            await stream.aclose()
            await asyncio.wait_for(wait_idle(engine), TIMEOUT)

            assert seq.num_completion_tokens < 64
            assert seq.status is SequenceStatus.FINISHED
            assert seq.finish_reason == "abort"
            assert engine._requests == {}
            assert engine._seq_to_request == {}

        asyncio.run(scenario())
    finally:
        asyncio.run(engine.shutdown())


def test_disconnect_before_admission_is_not_run(tiny_model):
    """Cancelling a request still sitting in the inbound queue must not run it."""
    import threading

    engine = make_engine(tiny_model)
    gate = threading.Event()
    real_step = engine.engine.step

    def stalled_step():
        gate.wait(10.0)
        return real_step()

    engine.engine.step = stalled_step
    try:
        async def scenario():
            blocker = asyncio.ensure_future(engine.generate("w3 w4", SamplingParams(max_tokens=8, ignore_eos=True), "blocker").__anext__())
            await asyncio.sleep(0.2)  # blocker admitted, engine thread parked in step()

            stream = engine.generate("w5 w6", SamplingParams(max_tokens=32, ignore_eos=True), "early-1")
            task = asyncio.ensure_future(stream.__anext__())
            await asyncio.sleep(0.1)  # early-1 registered but not yet submitted
            assert "early-1" in engine._requests
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

            gate.set()
            await asyncio.wait_for(wait_idle(engine), TIMEOUT)
            await asyncio.sleep(0.1)

            assert engine._requests == {}
            assert engine._seq_to_request == {}
            assert len(engine.engine.scheduler.waiting) == 0
            assert len(engine.engine.scheduler.running) == 0
            blocker.cancel()
            try:
                await blocker
            except (asyncio.CancelledError, StopAsyncIteration):
                pass

        asyncio.run(scenario())
    finally:
        gate.set()
        asyncio.run(engine.shutdown())

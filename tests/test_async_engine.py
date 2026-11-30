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

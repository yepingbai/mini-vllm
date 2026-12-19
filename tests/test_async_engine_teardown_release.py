"""Red-first pin: a request retired outside the step loop must return its KV blocks.

Both non-step-loop retirement paths -- ``_fail`` (fatal step, via
``_fail_pending``) and ``_abort_all`` -> ``_finish`` (shutdown) -- dropped the
request's bookkeeping but never handed the ``Sequence`` back to the scheduler.
The abandoned sequence therefore stayed in ``scheduler.running`` with its
``block_table`` still charged: ``63 free of 64, running=1`` after a clean
shutdown and ``62 free of 64, running=1`` after a fatal step.
"""

import asyncio

import pytest

from tests.test_async_engine import PROMPT, TIMEOUT, make_engine, wait_for_fatal

from mini_vllm.sampling_params import SamplingParams

BLOCK_TOLERANCE = 0


def assert_pool_restored(engine, what):
    scheduler = engine.engine.scheduler
    stats = scheduler.stats()
    assert len(scheduler.running) == 0, f"{what} left {len(scheduler.running)} sequence(s) running"
    assert len(scheduler.waiting) == 0, f"{what} left {len(scheduler.waiting)} sequence(s) waiting"
    assert scheduler.is_finished(), f"{what} left the scheduler busy"
    assert stats["num_free_kvcache_blocks"] == stats["num_kvcache_blocks"], (
        f"{what} leaked {stats['num_kvcache_blocks'] - stats['num_free_kvcache_blocks']} KV block(s)"
    )


def test_shutdown_returns_the_kv_blocks_of_a_streaming_request(tiny_model):
    engine = make_engine(tiny_model)

    async def scenario():
        stream = engine.generate(PROMPT, SamplingParams(max_tokens=8, ignore_eos=True))
        await asyncio.wait_for(stream.__anext__(), TIMEOUT)
        await asyncio.wait_for(engine.shutdown(), TIMEOUT)
        assert_pool_restored(engine, "shutdown")

    asyncio.run(asyncio.wait_for(scenario(), TIMEOUT))


def test_fatal_step_returns_the_kv_blocks_of_the_inflight_request(tiny_model):
    engine = make_engine(tiny_model)

    async def scenario():
        stream = engine.generate(PROMPT, SamplingParams(max_tokens=64, ignore_eos=True))
        await asyncio.wait_for(stream.__anext__(), TIMEOUT)
        real_call = engine.engine.model_runner.call

        def boom(name, *args, **kwargs):
            if name == "run":
                raise RuntimeError("boom")
            return real_call(name, *args, **kwargs)

        engine.engine.model_runner.call = boom
        with pytest.raises(RuntimeError):
            async for _ in stream:
                pass
        await wait_for_fatal(engine, "boom")
        assert_pool_restored(engine, "a fatal step")

    try:
        asyncio.run(asyncio.wait_for(scenario(), TIMEOUT))
    finally:
        asyncio.run(engine.shutdown())

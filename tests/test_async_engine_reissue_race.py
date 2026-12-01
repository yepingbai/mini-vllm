"""A finished request must free its request_id before the client can see it end.

``_process`` published the terminal output and the ``_DONE`` sentinel to the
caller's event loop *before* the worker popped ``_seq_to_request`` /
``_requests``.  The consumer resumes on that publish, so a retry issued from the
same coroutine -- no ``await`` in between -- could still find the just-completed
state in ``_requests`` and be refused:

    ValueError: request_id 'x' is already in flight

That is a wire-visible failure of the ordinary "stream it, then retry with the
same id" idiom, and ``stats()['active_requests']`` over-reports for the same
window.  Worse, the late pop is keyed by request_id, so a retry that *was*
accepted in the window would have its state evicted by the incumbent's pop.
``_finish`` (abort / stop string) had the identical ordering.

The fix only changes *when* the reservation is dropped: before the publish
instead of after it.  The window is a couple of instructions wide, so these
tests widen it deterministically -- after the terminal item is published, the
worker is held for a moment before it may continue -- which makes the ordering
observable instead of a timing accident.  The hold is inserted *after* the
publish in both variants, so it cannot create or hide the ordering itself.
"""

import asyncio
import time

import pytest

from mini_vllm import AsyncLLMEngine
from mini_vllm.engine.async_engine import _DONE
from mini_vllm.sampling_params import SamplingParams

pytestmark = pytest.mark.usefixtures("tiny_model")

TIMEOUT = 30.0
ROUNDS = 3
HOLD_S = 0.05


def make_engine(tiny_model):
    return AsyncLLMEngine(
        tiny_model,
        device="cpu",
        dtype="float32",
        max_model_len=128,
        max_num_seqs=4,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )


def params(**overrides):
    kwargs = dict(max_tokens=1, ignore_eos=True)
    kwargs.update(overrides)
    return SamplingParams(**kwargs)


def hold_worker_after_publish(engine, seconds=HOLD_S):
    """Keep the worker inside ``_emit`` once the terminal item is published.

    ``_emit`` hands the item to the caller's loop with ``call_soon_threadsafe``;
    the consumer can therefore run while the worker is still in the function.
    Sleeping there is a test-only window widener: it happens after the publish
    in both the buggy and the fixed ordering, so it exposes which one holds the
    reservation at that instant instead of deciding it.
    """
    real_emit = engine._emit

    def emit(state, item):
        real_emit(state, item)
        if item is _DONE or getattr(item, "finished", False):
            time.sleep(seconds)

    engine._emit = emit


def test_reissuing_request_id_immediately_after_the_final_chunk_is_accepted(tiny_model):
    """The retry starts in the same loop slice as the final chunk: it must work."""
    engine = make_engine(tiny_model)
    hold_worker_after_publish(engine)

    async def scenario():
        for round_no in range(ROUNDS):
            first = [chunk async for chunk in engine.generate("w3 w4", params(), request_id="reissue")]
            assert first and first[-1].finished is True
            # No ``await`` between the terminal chunk above and the claim below,
            # which is exactly what a synchronous retry does.
            try:
                second = [
                    chunk async for chunk in engine.generate("w3 w4", params(), request_id="reissue")
                ]
            except ValueError as exc:  # the pre-fix failure
                raise AssertionError(
                    f"round {round_no}: legal request_id retry refused: {exc}"
                ) from exc
            assert second and second[-1].finished is True

    try:
        asyncio.run(asyncio.wait_for(scenario(), TIMEOUT))
    finally:
        asyncio.run(engine.shutdown())


def test_stats_shows_no_active_request_once_the_final_chunk_is_published(tiny_model):
    """A client that stops at the terminal chunk must not still be counted."""
    engine = make_engine(tiny_model)
    hold_worker_after_publish(engine)

    async def scenario():
        for round_no in range(ROUNDS):
            async for chunk in engine.generate("w3 w4", params()):
                if chunk.finished:
                    # The caller is done the instant this chunk is published.
                    active = engine.stats()["active_requests"]
                    assert active == 0, (
                        f"round {round_no}: final chunk published while stats() "
                        f"still reports {active} active"
                    )
                    break

    try:
        asyncio.run(asyncio.wait_for(scenario(), TIMEOUT))
    finally:
        asyncio.run(engine.shutdown())

"""A shutdown must close the door before it starts waiting for the worker.

``AsyncLLMEngine.shutdown()`` used to queue a control message and then join the
step thread, and the ``_shutdown`` event was only ever set by the worker when it
drained that message.  Between the call and the drain the facade still looked
alive: ``_raise_if_closed()`` read an unset event, the request was claimed and
enqueued, and the post-enqueue guard read the same unset event, so the caller
awaited a queue that only the worker's ``finally`` would ever touch.  A generate
issued in that window was therefore accepted -- and then finished by
``_abort_all("abort")`` as if the client had cancelled it, or, if the thread was
already past its last drain, never finished at all.

The window is reproduced deterministically by holding the control queue: the
worker is alive and looping, ``shutdown()`` has been called, and the shutdown
message is simply not visible to the worker yet.
"""

import asyncio
import queue
import threading

import pytest

from mini_vllm import AsyncLLMEngine
from mini_vllm.sampling_params import SamplingParams

pytestmark = pytest.mark.usefixtures("tiny_model")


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


class _HeldControl:
    """A control queue that withholds every message until ``release()``.

    That is exactly the shutdown window: the facade has already returned from
    ``shutdown()``'s put, and the worker has not drained it yet.
    """

    def __init__(self):
        self._items = []
        self._lock = threading.Lock()
        self._released = threading.Event()

    def put(self, item, *args, **kwargs):
        with self._lock:
            self._items.append(item)

    def get_nowait(self):
        if not self._released.is_set():
            raise queue.Empty
        with self._lock:
            if not self._items:
                raise queue.Empty
            return self._items.pop(0)

    def pending(self):
        with self._lock:
            return list(self._items)

    def release(self):
        self._released.set()


async def collect(engine, prompt):
    out = []
    async for chunk in engine.generate(prompt, SamplingParams(max_tokens=2)):
        out.append(chunk)
    return out


def test_a_generate_started_after_shutdown_is_refused_while_the_worker_still_runs(
    tiny_model,
):
    engine = make_engine(tiny_model)
    held = _HeldControl()
    engine._control = held

    async def scenario():
        closer = asyncio.create_task(engine.shutdown())
        try:
            # Give ``shutdown()`` time to call put() and reach the join.
            await asyncio.sleep(0.05)
            # The message was put and never drained, so this is exactly the
            # window: shutdown() has been called and the worker has not seen it.
            assert held.pending() == [("shutdown", None)]
            # The engine is nonetheless closed by contract from the moment
            # shutdown() was called: the request must be refused at admission,
            # not served, and not abort()ed later by the worker's finally.
            with pytest.raises(RuntimeError, match="shut down"):
                await asyncio.wait_for(collect(engine, "w1 w2"), 2.0)
        finally:
            held.release()
            await asyncio.wait_for(closer, 10.0)

    asyncio.run(scenario())


def test_a_generate_after_a_finished_shutdown_is_refused(tiny_model):
    """Control: the already-covered path must keep refusing requests."""
    engine = make_engine(tiny_model)
    asyncio.run(engine.shutdown())
    with pytest.raises(RuntimeError, match="shut down"):
        asyncio.run(collect(engine, "w1 w2"))

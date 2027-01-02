"""Construction-time reproduction for cycle 183001 (duplicate live request_id).

Drop this file into ``tests/`` next to the suite's ``conftest.py`` (it needs the
``tiny_model`` fixture) and run::

    python -m pytest -q tests/repro_duplicate_request_id.py -s

It parks the worker thread on its first ``step()`` so the incumbent request is
guaranteed to be *in flight*, then starts a second ``generate()`` with the same
``request_id`` and reports what the engine did with both.

Observed on the base commit (355a8ed, defect present):

    fatal? True err= AssertionError()
    first -> 'HUNG'
    second -> 'RuntimeError: engine is in a fatal state: '
    _seq_to_request == {1: 'dup'}
    _requests keys == []
    free blocks 64 -> 63

Observed with the fix (this cycle):

    fatal? False err= None
    first -> 'w64 w65 w78 w14 w92 w36 w78 w5'
    second -> "ValueError: request_id 'dup' is already in flight"
    _seq_to_request == {}
    _requests keys == []
    free blocks 64 -> 64
"""

import asyncio
import threading

import pytest

from mini_vllm import AsyncLLMEngine
from mini_vllm.sampling_params import SamplingParams

pytestmark = pytest.mark.usefixtures("tiny_model")


def make(tiny_model):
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


class Gate:
    """Wrap ``LLMEngine.step`` so the worker blocks after one real step."""

    def __init__(self, fn):
        self.fn = fn
        self.release = threading.Event()

    def __call__(self, *a, **k):
        out = self.fn(*a, **k)
        self.release.wait(10.0)
        return out


async def drain(engine, prompt, **params):
    request_id = params.pop("request_id")
    return [
        c
        async for c in engine.generate(
            prompt, SamplingParams(**params), request_id=request_id
        )
    ]


def test_repro(tiny_model):
    engine = make(tiny_model)
    gate = Gate(engine.engine.step)
    engine.engine.step = gate
    bm = engine.engine.scheduler.block_manager
    free_before = bm.num_free_blocks

    async def main():
        first = asyncio.create_task(
            drain(engine, "w3 w4", temperature=0.0, max_tokens=8, request_id="dup")
        )
        for _ in range(500):  # wait until the worker owns the id
            if "dup" in engine._requests:
                break
            await asyncio.sleep(0.01)
        second = asyncio.create_task(
            drain(engine, "w5 w6", temperature=0.0, max_tokens=8, request_id="dup")
        )
        await asyncio.sleep(0.3)  # let the duplicate reach generate()
        gate.release.set()
        results = {}
        for name, task in (("first", first), ("second", second)):
            try:
                results[name] = "".join(
                    o.text for o in (await asyncio.wait_for(task, 5.0))[-1].outputs
                )
            except asyncio.TimeoutError:
                results[name] = "HUNG"
            except BaseException as exc:
                results[name] = f"{type(exc).__name__}: {exc}"
        return results

    results = asyncio.run(main())
    print("\n=== 183001 repro ===")
    print("fatal?", engine.is_fatal(), "err=", repr(engine.fatal_error))
    print("first ->", repr(results["first"]))
    print("second ->", repr(results["second"]))
    print("_seq_to_request ==", engine._seq_to_request)
    print("_requests keys ==", list(engine._requests))
    print("free blocks", free_before, "->", bm.num_free_blocks)
    asyncio.run(engine.shutdown())

"""A detokenizer-construction failure must fail one request, not the engine.

``AsyncLLMEngine._submit`` admits the Sequence first (async_engine.py:323) and
builds the ``IncrementalDetokenizer`` afterwards (:339).  When that construction
raises -- any malformed ``stop`` before cycle 063119, and any other failure
after it -- the exception used to escape ``_submit`` -> ``_drain_requests`` ->
the step loop's own ``except BaseException`` (:291).  Observed on the current
tree: the whole engine goes fatal, every concurrent and later request fails with
"engine is in a fatal state", and the admitted Sequence is stranded in
``scheduler.waiting`` (``_fail_pending``/``_fail`` never abort it).

The contract these tests pin: the failure is attributable to the one request,
its Sequence is rolled back exactly once, and the engine keeps serving.
Every await is bounded, so a regression to a true hang fails instead of blocking.
"""

import asyncio

import pytest

import mini_vllm.engine.async_engine as async_engine
from mini_vllm import AsyncLLMEngine
from mini_vllm.sampling_params import SamplingParams

pytestmark = pytest.mark.usefixtures("tiny_model")

TIMEOUT = 10.0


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


async def drain(generate):
    out = []
    async for chunk in generate:
        out.append(chunk)
    return out


async def construction_failure_then_recovery(engine):
    real = async_engine.IncrementalDetokenizer
    armed = {"on": True}

    def flaky(*args, **kwargs):
        # Raise only for the malformed request; the recovery request below uses
        # the real constructor, so liveness is actually exercised.
        if armed["on"]:
            raise TypeError("boom: detokenizer construction failed")
        return real(*args, **kwargs)

    async_engine.IncrementalDetokenizer = flaky
    seen = []
    try:
        with pytest.raises(TypeError, match="detokenizer construction failed"):
            seen = await asyncio.wait_for(
                drain(
                    engine.generate(
                        "w3 w4", SamplingParams(max_tokens=8), request_id="bad"
                    )
                ),
                TIMEOUT,
            )
        # Disarm *before* asserting: the recovery request below must succeed.
        armed["on"] = False
        # The failure belongs to this request: no partial output, no global damage.
        assert seen == []
        assert engine.is_fatal() is False, (
            "one malformed request killed the worker thread"
        )
        # No leaked bookkeeping for the half-admitted request.
        assert "bad" not in engine._requests
        assert engine.stats()["active_requests"] == 0
        assert engine._seq_to_request == {}
        # The Sequence must be rolled back out of the scheduler, not stranded.
        assert list(engine.engine.scheduler.waiting) == [], (
            "the admitted Sequence was left in the scheduler"
        )
        assert list(engine.engine.scheduler.running) == []

        # ... and the engine still serves the next caller.
        out = await asyncio.wait_for(
            drain(
                engine.generate(
                    "w3 w4", SamplingParams(max_tokens=4), request_id="after"
                )
            ),
            TIMEOUT,
        )
        assert out and out[-1].finished
        assert out[-1].outputs[0].text
    finally:
        armed["on"] = False
        async_engine.IncrementalDetokenizer = real


def test_detokenizer_construction_failure_fails_only_that_request(tiny_model):
    engine = make_engine(tiny_model)
    try:
        asyncio.run(construction_failure_then_recovery(engine))
    finally:
        asyncio.run(engine.shutdown())


def test_valid_request_still_completes_after_the_boundary_change(tiny_model):
    """Value preservation: the happy path is unchanged instruction-for-instruction."""
    engine = make_engine(tiny_model)

    async def run():
        out = await asyncio.wait_for(
            drain(
                engine.generate(
                    "w3 w4", SamplingParams(max_tokens=6), request_id="ok"
                )
            ),
            TIMEOUT,
        )
        final = out[-1]
        assert final.finished is True
        assert tuple(final.outputs[0].token_ids) == (123, 1)
        assert final.outputs[0].text == "w123"
        assert final.outputs[0].finish_reason == "stop"
        assert len(out) == 2

    try:
        asyncio.run(run())
    finally:
        asyncio.run(engine.shutdown())

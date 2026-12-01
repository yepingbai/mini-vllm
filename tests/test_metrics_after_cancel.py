"""The abort/close path must settle /metrics, not freeze it at the last step."""

import asyncio

import pytest

from mini_vllm import AsyncLLMEngine
from mini_vllm.sampling_params import SamplingParams

pytestmark = pytest.mark.usefixtures("tiny_model")

PROMPT = "w3 w4 w5 w6"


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


async def wait_idle(engine, deadline=10.0):
    waited = 0.0
    while waited < deadline:
        if engine.stats()["active_requests"] == 0:
            return
        await asyncio.sleep(0.01)
        waited += 0.01
    raise AssertionError(f"engine never went idle: {engine.stats()}")


async def cancel_mid_stream(engine, n_chunks=3, request_id=None):
    """Read ``n_chunks`` real chunks, then hang up like a dropped client."""
    gen = engine.generate(
        PROMPT,
        SamplingParams(max_tokens=32, ignore_eos=True),
        request_id=request_id,
    )
    got = []
    async for chunk in gen:
        got.append(chunk)
        if len(got) >= n_chunks:
            break
    await gen.aclose()  # the `finally` in generate() queues the abort
    await wait_idle(engine)
    return got


def test_metrics_settle_after_a_client_disconnects_mid_stream(tiny_model, tokenizer):
    n_prompt = len(tokenizer.encode(PROMPT, add_special_tokens=False))

    async def main():
        engine = make_engine(tiny_model)
        try:
            got = await cancel_mid_stream(engine)
            assert len(got) >= 3
            before = engine.stats()
            # Nothing is left to run, so the gauges must describe an idle engine.
            assert before["running"] == 0, (
                "the engine is idle with every block free, but /metrics still "
                f"reports a decode loop of {before['running']} sequence(s)"
            )
            assert before["waiting"] == 0
            assert before["kv_cache_usage"] == 0.0, (
                f"kv_cache_usage frozen at {before['kv_cache_usage']}"
            )
            # The request was admitted and its prompt was prefilled, so it is billed.
            assert before["requests"] == 1
            assert before["prompt_tokens"] == n_prompt, (
                f"one admitted request with a {n_prompt}-token prompt, but "
                f"prompt_tokens is {before['prompt_tokens']}"
            )
            assert before["generation_tokens"] >= len(got) - 1, (
                "the tokens the client already received were never billed: "
                f"{before['generation_tokens']} < {len(got) - 1}"
            )
        finally:
            await engine.shutdown()

    asyncio.run(main())


def test_a_cancelled_request_does_not_desynchronise_later_counters(tiny_model, tokenizer):
    """Anti-leniency control: a 'zero the counters on abort' fix must fail here."""
    n_prompt = len(tokenizer.encode(PROMPT, add_special_tokens=False))

    async def main():
        engine = make_engine(tiny_model)
        try:
            got = await cancel_mid_stream(engine)
            completed = []
            async for chunk in engine.generate(
                PROMPT, SamplingParams(max_tokens=8, ignore_eos=True)
            ):
                completed.append(chunk)
            assert completed[-1].finished
            await wait_idle(engine)
            after = engine.stats()
            assert after["requests"] == 2, after
            assert after["prompt_tokens"] == 2 * n_prompt, (
                "two admitted requests, each with a "
                f"{n_prompt}-token prompt, but prompt_tokens is {after['prompt_tokens']}"
            )
            assert after["generation_tokens"] >= (len(got) - 1) + 8, after
            assert after["running"] == 0 and after["kv_cache_usage"] == 0.0, after
        finally:
            await engine.shutdown()

    asyncio.run(main())

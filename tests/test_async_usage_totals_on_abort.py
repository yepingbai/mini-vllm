"""Red-first: an aborted request must still land in the engine's token totals.

``_submit`` bills ``self._totals["requests"] += 1`` the moment a request is
admitted, but ``prompt_tokens`` / ``generation_tokens`` are only incremented in
``_process``'s normal-completion branch.  ``_finish`` -- the abort/error path --
computes a correct ``UsageInfo`` for the terminal chunk and then drops it, so
the same request is counted in ``requests`` and in the client's ``usage`` but
contributes zero tokens to ``stats()`` / ``GET /metrics`` forever.

Run: PYTHONPATH=. python -m pytest <this file> -q
On HEAD 1f5bb442 the assertion on ``prompt_tokens`` fails with 0 != 3.
"""

import asyncio
import threading

import pytest

from mini_vllm import AsyncLLMEngine
from mini_vllm.sampling_params import SamplingParams
from tests.tiny_model import build_tiny_model, build_tokenizer

PROMPT = "w3 w4 w5"
TIMEOUT = 20.0


@pytest.fixture(scope="module")
def tiny_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("l7-tiny")
    build_tiny_model(str(path))
    build_tokenizer(str(path))
    return str(path)


@pytest.fixture()
def engine(tiny_path):
    eng = AsyncLLMEngine(
        tiny_path,
        device="cpu",
        dtype="float32",
        max_model_len=128,
        max_num_seqs=4,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )
    yield eng
    asyncio.run(eng.shutdown())


class _Gate:
    """Freeze the worker inside ``step`` until released."""

    def __init__(self, real, predicate=lambda *a, **k: True):
        self._real = real
        self._predicate = predicate
        self.entered = threading.Event()
        self.release = threading.Event()
        self.left = threading.Event()

    def __call__(self, *args, **kwargs):
        if not self._predicate(*args, **kwargs):
            return self._real(*args, **kwargs)
        self.entered.set()
        assert self.release.wait(TIMEOUT), "the gate was never released"
        try:
            return self._real(*args, **kwargs)
        finally:
            self.left.set()


async def wait_event(event, what, timeout=TIMEOUT):
    loop = asyncio.get_running_loop()
    ok = await asyncio.wait_for(loop.run_in_executor(None, event.wait, timeout), timeout + 1.0)
    assert ok, f"the worker never {what}"


def test_aborted_request_is_billed_in_stats(engine):
    async def scenario():
        drained = threading.Event()
        real_drain = engine._drain_control

        def drain_and_signal():
            real_drain()
            drained.set()

        engine._drain_control = drain_and_signal
        gate = _Gate(engine.engine.step)
        engine.engine.step = gate
        terminal = []
        try:
            stream = engine.generate(
                PROMPT, SamplingParams(temperature=0.0, max_tokens=64, ignore_eos=True), "abort-usage"
            )
            task = asyncio.ensure_future(stream.__anext__())
            await wait_event(gate.entered, "entered step()")

            state = engine._requests["abort-usage"]
            assert state.seq is not None, "the request was never admitted"
            seq = state.seq

            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            drained.clear()                # the worker is inside step(); it cannot drain
            gate.release.set()
            await wait_event(gate.left, "left step()")
            await wait_event(drained, "drained the abort")

            for _ in range(400):
                if engine.stats()["active_requests"] == 0:
                    break
                await asyncio.sleep(0.01)
            stats = engine.stats()
            assert seq.finish_reason == "abort", f"finish_reason={seq.finish_reason!r}"
            assert stats["requests"] == 1

            # The engine's own counters must agree with what it told the client.
            assert stats["prompt_tokens"] == seq.num_prompt_tokens, (
                f"stats() prompt_tokens={stats['prompt_tokens']} but the request consumed "
                f"{seq.num_prompt_tokens} prompt tokens"
            )
            assert stats["generation_tokens"] == seq.num_completion_tokens, (
                f"stats() generation_tokens={stats['generation_tokens']} but the request "
                f"generated {seq.num_completion_tokens} tokens"
            )
        finally:
            gate.release.set()
            engine.engine.step = gate._real
            engine._drain_control = real_drain

    asyncio.run(scenario())


def test_normal_completion_is_billed_exactly_once(engine):
    """Control: the abort-path billing must not double count a clean finish."""

    async def scenario():
        text, ids, usage = "", [], None
        async for out in engine.generate(
            PROMPT, SamplingParams(temperature=0.0, max_tokens=4, ignore_eos=True), "clean"
        ):
            text = out.outputs[0].text
            ids = list(out.outputs[0].token_ids)
            usage = out.usage
        stats = engine.stats()
        assert stats["requests"] == 1
        assert stats["prompt_tokens"] == usage.prompt_tokens == 3
        assert stats["generation_tokens"] == usage.completion_tokens == len(ids)

    asyncio.run(scenario())

"""Non-finite sampling parameters must be refused, not crash the engine.

``SamplingParams.__post_init__`` range-checked ``temperature``, ``top_p`` and
``repetition_penalty`` with ``<``/``<=`` comparisons, all of which are *false*
for ``NaN``, so ``temperature=nan`` was accepted; ``+inf`` (what an HTTP client
gets from ``json.loads("1e400")``) slipped through the same "not too small"
tests.  The integer counts had no type check at all, so ``max_tokens=nan`` was
accepted too.

A NaN temperature does not degrade the request, it kills the engine: the sampler
divides the logits by NaN, the all-NaN probabilities scrub to zeros and
``torch.multinomial`` raises ``invalid multinomial distribution``.  That happens
*after* the scheduler allocated the step's KV blocks, so offline every later
``generate`` re-raises on the leaked sequence and leaks one more block per call,
and the async engine turns the error into a fatal state for every in-flight
request.

This file pins the constructor contract and its engine-level consequences: every
non-finite numeric field is refused by name before any sequence is admitted, and
a refused request moves neither the KV block ledger nor the async engine's
liveness. The complementary case -- NaN *logits* from a legal request, which needs
a sampler-side fallback and is a separate variable -- is deliberately out of scope.
"""

import pytest
import torch
from fastapi.testclient import TestClient

from mini_vllm import AsyncLLMEngine, LLM, SamplingParams
from mini_vllm.server.api_server import create_app

ENGINE_KWARGS = dict(
    device="cpu",
    dtype="float32",
    max_model_len=128,
    max_num_seqs=4,
    max_num_batched_tokens=128,
    kvcache_block_size=4,
    num_kvcache_blocks=64,
    enforce_eager=True,
)

NON_FINITE = (float("nan"), float("inf"), float("-inf"))


def build_llm(model: str) -> LLM:
    return LLM(model, **ENGINE_KWARGS)


# --------------------------------------------------------------------------- #
# 1. Every numeric field refuses a value the old comparisons let through
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("bad", NON_FINITE, ids=["nan", "inf", "-inf"])
@pytest.mark.parametrize(
    "field", ["temperature", "top_p", "repetition_penalty"]
)
def test_non_finite_float_fields_are_refused_by_name(field, bad):
    with pytest.raises(ValueError, match=field):
        SamplingParams(**{field: bad})


@pytest.mark.parametrize("bad", NON_FINITE, ids=["nan", "inf", "-inf"])
@pytest.mark.parametrize("field", ["max_tokens", "min_tokens", "top_k"])
def test_non_finite_counts_are_refused_before_any_comparison(field, bad):
    with pytest.raises(ValueError, match=field):
        SamplingParams(**{field: bad})


@pytest.mark.parametrize("field", ["max_tokens", "min_tokens", "top_k"])
@pytest.mark.parametrize("bad", [1.0, 2.5, True, "8"], ids=["float", "fraction", "bool", "str"])
def test_counts_must_be_plain_integers(field, bad):
    # A float count quietly truncates in the sampler/budget arithmetic, and
    # ``True`` is an ``int`` subclass: both used to be accepted.
    with pytest.raises(ValueError, match=field):
        SamplingParams(**{field: bad})


@pytest.mark.parametrize("bad", NON_FINITE + (True, -1, 2**63), ids=None)
def test_seed_still_refuses_non_integers_and_out_of_range(bad):
    with pytest.raises(ValueError, match="seed"):
        SamplingParams(seed=bad)


def test_the_guards_do_not_narrow_the_legal_range():
    # Negative control: every legal spelling of "disabled"/"default" survives.
    assert SamplingParams(top_k=0).top_k == -1
    assert SamplingParams(top_k=-1).top_k == -1
    params = SamplingParams(
        temperature=0.0, top_p=1.0, top_k=40, repetition_penalty=0.5,
        max_tokens=4, min_tokens=0, seed=2**63 - 1,
    )
    assert (params.temperature, params.top_p, params.top_k) == (0.0, 1.0, 40)
    assert SamplingParams(seed=None).seed is None


# --------------------------------------------------------------------------- #
# 2. Sampler contract is a separate variable and is not pinned here
# --------------------------------------------------------------------------- #


def _sample(logits: torch.Tensor, temperature: float = 1.0) -> list[int]:
    temperatures = torch.full((logits.size(0),), temperature, dtype=torch.float32)
    return [int(t) for t in Sampler()(logits, temperatures)]


def test_nan_request_is_refused_before_the_engine_sees_it(tiny_model):
    llm = build_llm(tiny_model)
    try:
        before = llm.stats()
        with pytest.raises(ValueError, match="temperature"):
            llm.generate(
                ["w3 w4", "w5 w6"],
                [SamplingParams(max_tokens=3, temperature=0.0),
                 SamplingParams(max_tokens=3, temperature=float("nan"))],
                use_tqdm=False,
            )
        after = llm.stats()
        assert (after["waiting"], after["running"]) == (0, 0)
        assert after["num_free_kvcache_blocks"] == before["num_free_kvcache_blocks"]
        assert llm.is_finished()

        result = llm.generate(["w3 w4"], SamplingParams(max_tokens=2, temperature=0.0),
                              use_tqdm=False)
        assert len(result) == 1 and len(result[0]["token_ids"]) == 2
        assert llm.stats()["num_free_kvcache_blocks"] == before["num_free_kvcache_blocks"]
    finally:
        llm.exit()


# --------------------------------------------------------------------------- #
# 4. Async: the refused request does not turn the worker fatal
# --------------------------------------------------------------------------- #


def test_async_nan_request_is_refused_and_the_engine_stays_alive(tiny_model):
    import asyncio

    engine = AsyncLLMEngine(tiny_model, **ENGINE_KWARGS)

    async def drain(prompt, params, request_id):
        last = None
        async for out in engine.generate(prompt, params, request_id):
            last = out
        return last

    async def main():
        before = engine.engine.stats()
        with pytest.raises(ValueError, match="temperature"):
            await drain("w3 w4", SamplingParams(max_tokens=3, temperature=float("nan")), "nan-1")
        assert not engine.is_fatal(), engine.fatal_error
        assert (engine.stats()["waiting"], engine.stats()["running"]) == (0, 0)

        out = await drain("w3 w4", SamplingParams(max_tokens=2, temperature=0.0), "ok-1")
        assert len(out.outputs[0].token_ids) == 2
        assert out.finished and not engine.is_fatal()
        # ``stats()`` on the async facade is a step-time snapshot; the block
        # ledger lives on the owned engine and is current whenever the worker is idle.
        assert engine.engine.stats()["num_free_kvcache_blocks"] == \
            before["num_free_kvcache_blocks"]

    try:
        asyncio.run(main())
    finally:
        asyncio.run(engine.shutdown())


# --------------------------------------------------------------------------- #
# 5. HTTP: the public entry point reports it as a client error, not uniform
#    sampling, and the engine keeps its blocks
# --------------------------------------------------------------------------- #


def test_http_temperature_1e400_is_a_400_naming_temperature(tiny_model):
    engine = AsyncLLMEngine(tiny_model, **ENGINE_KWARGS)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as client:
        before = engine.engine.stats()
        # Sent as raw JSON text: ``json.loads("1e400")`` is ``inf`` without raising,
        # while ``httpx`` would serialise ``float("inf")`` as invalid JSON.
        body = '{"model": "tiny", "prompt": "w3 w4", "max_tokens": 2, "temperature": 1e400}'
        response = client.post("/v1/completions", content=body,
                               headers={"content-type": "application/json"})
        assert response.status_code == 400, response.text
        error = response.json()["error"]
        assert error["type"] == "invalid_request_error"
        assert "temperature" in error["message"]
        # ``stats()`` on the async facade is a step-time snapshot; the block
        # ledger lives on the owned engine and is current whenever the worker is idle.
        assert engine.engine.stats()["num_free_kvcache_blocks"] == \
            before["num_free_kvcache_blocks"]

        # The engine is still healthy: an ordinary completion succeeds.
        ok = client.post("/v1/completions",
                         json={"model": "tiny", "prompt": "w3 w4", "max_tokens": 2,
                               "temperature": 0.0})
        assert ok.status_code == 200, ok.text
        assert ok.json()["usage"]["completion_tokens"] == 2, ok.text

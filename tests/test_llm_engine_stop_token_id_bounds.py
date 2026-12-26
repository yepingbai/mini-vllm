"""An out-of-vocabulary ``stop_token_ids`` entry must be refused at admission.

``stop_token_ids`` is compared against sampled ids (``scheduler.py``'s finish
check, the detokenizer's trim), and the sampler draws only inside
``[0, vocab_size)``, so an id outside that interval can never fire.  Left
unchecked the engine does not fail -- it *ignores* the stop condition: the
request runs to ``max_tokens`` and answers ``finish_reason='length'``, which is
indistinguishable from a model that never produced the token, while
``prepare_bans`` filters the same id out of the logit ban list and thereby
hides the mistake a second time.

The HTTP surface has answered this with a typed
``400 invalid_request_error`` for a while (``api_server.py``'s
``_refuse_unreachable_stop_ids``), and it does so *before* the engine is
reached, so an engine-level caller -- the offline ``LLM`` API, or any embedding
of ``LLMEngine`` -- was the only place where the identical client mistake went
through silently.  The guard added in ``add_request`` runs before any
``Sequence`` exists, so unlike the prompt-id case there is no block to roll
back: refused means nothing was charged.

These tests are red on the unpatched tree: ``[-1]`` returns the same tokens as
no stop at all with ``finish_reason='length'``.
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

from mini_vllm import LLM, SamplingParams
from mini_vllm.server.api_server import create_app

# The tiny checkpoint's embedding table has 128 rows and its tokenizer is built
# for the same vocabulary, so ``token_id_upper_bound`` is exactly 128 here.
VOCAB = 128
BAD_STOP_IDS = [-1, VOCAB, 9999, 2**31 - 1]

PARAMS = SamplingParams(temperature=0.0, max_tokens=4, ignore_eos=True)


def build_llm(tiny_model):
    return LLM(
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


@pytest.mark.parametrize("bad_id", BAD_STOP_IDS, ids=repr)
def test_out_of_vocabulary_stop_id_is_refused_and_leaves_the_engine_clean(
    tiny_model, prompt_ids, bad_id
):
    """Red on the unpatched tree: the stop condition is silently dropped.

    The refusal must be a ``ValueError`` with the same wording the HTTP layer
    uses, must leave nothing queued and no block charged, and must not disturb a
    healthy request afterwards.
    """
    llm = build_llm(tiny_model)
    try:
        expected = llm.generate([prompt_ids], PARAMS, use_tqdm=False)[0]
        params = SamplingParams(
            temperature=0.0,
            max_tokens=4,
            ignore_eos=True,
            stop_token_ids=[bad_id],
        )

        with pytest.raises(
            ValueError,
            match=(
                rf"^stop token id {bad_id} is outside the model vocabulary "
                rf"\[0, {VOCAB}\)$"
            ),
        ):
            llm.generate([prompt_ids], params, use_tqdm=False)

        assert llm.scheduler.is_finished()
        stats = llm.stats()
        assert stats["waiting"] == 0
        assert stats["running"] == 0
        assert stats["num_free_kvcache_blocks"] == stats["num_kvcache_blocks"]

        after = llm.generate([prompt_ids], PARAMS, use_tqdm=False)[0]
        assert after["token_ids"] == expected["token_ids"]
    finally:
        llm.exit()


def test_a_legal_stop_id_still_fires(tiny_model, prompt_ids):
    """The bound must not over-reject: an id the model really draws still stops.

    ``stop_token_ids`` is optional and unused by every benchmark, so this pins
    the untouched path: the first greedy token, given as the stop id, ends the
    request with ``finish_reason='stop'`` and a one-token list.
    """
    llm = build_llm(tiny_model)
    try:
        baseline = llm.generate([prompt_ids], PARAMS, use_tqdm=False)[0]
        first_token = baseline["token_ids"][0]
        params = SamplingParams(
            temperature=0.0,
            max_tokens=4,
            ignore_eos=True,
            stop_token_ids=[first_token],
        )

        result = llm.generate([prompt_ids], params, use_tqdm=False)[0]

        assert result["token_ids"] == [first_token]
        assert result["finish_reason"] == "stop"
    finally:
        llm.exit()


def test_empty_stop_token_ids_list_costs_nothing(tiny_model, prompt_ids):
    """``stop_token_ids=[]`` is the default shape and must not be validated."""
    llm = build_llm(tiny_model)
    try:
        params = SamplingParams(
            temperature=0.0, max_tokens=4, ignore_eos=True, stop_token_ids=[]
        )
        expected = llm.generate([prompt_ids], PARAMS, use_tqdm=False)[0]
        result = llm.generate([prompt_ids], params, use_tqdm=False)[0]
        assert result["token_ids"] == expected["token_ids"]
        assert result["finish_reason"] == expected["finish_reason"]
    finally:
        llm.exit()


def test_prompt_guard_keeps_its_message_when_both_ids_are_bad(tiny_model):
    """Ordering: a bad prompt id must still report the prompt, not the stop.

    The HTTP layer checks the prompt first as well, so the two transports agree
    on which defect wins when one request carries both.
    """
    llm = build_llm(tiny_model)
    try:
        with pytest.raises(ValueError, match=r"^prompt token id 128 is outside"):
            llm.generate(
                [[128]],
                SamplingParams(
                    temperature=0.0,
                    max_tokens=2,
                    ignore_eos=True,
                    stop_token_ids=[-1],
                ),
                use_tqdm=False,
            )
    finally:
        llm.exit()


def test_engine_message_matches_the_http_400(tiny_model, prompt_ids):
    """Parity: offline and served callers get one message for one mistake."""
    from mini_vllm import AsyncLLMEngine

    engine = AsyncLLMEngine(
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
    app = create_app(
        engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            "/v1/completions",
            json={"prompt": "w3 w4 w5", "max_tokens": 2, "stop_token_ids": [9999]},
        )
        assert response.status_code == 400, response.text
        http_message = response.json()["error"]["message"]
    asyncio.run(engine.shutdown())

    llm = build_llm(tiny_model)
    try:
        with pytest.raises(ValueError) as excinfo:
            llm.generate(
                [prompt_ids],
                SamplingParams(
                    temperature=0.0,
                    max_tokens=2,
                    ignore_eos=True,
                    stop_token_ids=[9999],
                ),
                use_tqdm=False,
            )
    finally:
        llm.exit()

    assert str(excinfo.value) == http_message

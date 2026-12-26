"""A ``stop_token_ids`` entry outside the model vocabulary must be a 400.

``stop_token_ids`` is compared against sampled ids, and the sampler draws only
inside ``[0, vocab_size)``, so an id outside that range can never fire.  Today
such a request is accepted with ``200``, generation runs to ``max_tokens`` and
the response says ``finish_reason="length"``: the client's stop condition is
silently ignored, and nothing in the answer distinguishes it from a model that
simply never produced the token.

The very same client mistake is already a typed ``400 invalid_request_error``
when the id arrives as a prompt token (``prompt token id ... is outside the
model vocabulary``) or on ``/v1/detokenize`` (``token id ...``).  ``stop`` was
the last token-id field that disagreed.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm import AsyncLLMEngine
from mini_vllm.server.api_server import create_app

pytestmark = pytest.mark.usefixtures("tiny_model")

VOCAB = 128  # the tiny model's embedding rows, i.e. the sampler's draw range


@pytest.fixture()
def engine(tiny_model):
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


@pytest.fixture()
def client(engine):
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.mark.parametrize("bad_id", [-1, VOCAB, 9999])
def test_unreachable_stop_id_is_a_typed_client_error(client, bad_id):
    response = client.post(
        "/v1/completions",
        json={"prompt": "w3 w4 w5", "max_tokens": 2, "stop_token_ids": [bad_id]},
    )
    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["type"] == "invalid_request_error"
    assert error["message"] == (
        f"stop token id {bad_id} is outside the model vocabulary [0, {VOCAB})"
    )


def test_chat_agrees_with_completions_on_the_same_stop_id(client):
    chat = client.post(
        "/v1/chat/completions",
        json={
            "messages": [{"role": "user", "content": "w3 w4"}],
            "max_tokens": 2,
            "stop_token_ids": [9999],
        },
    )
    cmpl = client.post(
        "/v1/completions",
        json={"prompt": "w3 w4", "max_tokens": 2, "stop_token_ids": [9999]},
    )
    assert chat.status_code == cmpl.status_code == 400
    assert chat.json()["error"]["type"] == cmpl.json()["error"]["type"]
    assert chat.json()["error"]["message"] == cmpl.json()["error"]["message"]


def test_the_prompt_path_and_the_stop_path_name_the_same_bound(client):
    prompt = client.post("/v1/completions", json={"prompt": [9999], "max_tokens": 1})
    stop = client.post(
        "/v1/completions",
        json={"prompt": "w3 w4", "max_tokens": 1, "stop_token_ids": [9999]},
    )
    assert prompt.status_code == stop.status_code == 400
    assert prompt.json()["error"]["type"] == stop.json()["error"]["type"]
    # Two different fields, one vocabulary: the numbers must agree.
    assert f"[0, {VOCAB})" in prompt.json()["error"]["message"]
    assert f"[0, {VOCAB})" in stop.json()["error"]["message"]


def test_a_valid_stop_id_does_not_change_the_answer(client):
    """An in-range id is accepted and leaves the response byte-identical."""
    plain = client.post(
        "/v1/completions",
        json={"prompt": "w3 w4 w5 w6 w7 w8 w9 w10", "max_tokens": 4, "temperature": 0},
    )
    with_stop = client.post(
        "/v1/completions",
        json={
            "prompt": "w3 w4 w5 w6 w7 w8 w9 w10",
            "max_tokens": 4,
            "temperature": 0,
            "stop_token_ids": [VOCAB - 1],
        },
    )
    assert plain.status_code == with_stop.status_code == 200
    # ``id``/``created`` are per-request; the generation must not differ.
    for field in ("choices", "usage"):
        assert plain.json()[field] == with_stop.json()[field]


@pytest.mark.parametrize("stop_ids", [None, []])
def test_absent_or_empty_stop_ids_still_work(client, stop_ids):
    body = {"prompt": "w3 w4 w5", "max_tokens": 2, "temperature": 0}
    if stop_ids is not None:
        body["stop_token_ids"] = stop_ids
    response = client.post("/v1/completions", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["choices"][0]["finish_reason"] in {"length", "stop"}


def test_a_runaway_list_keeps_its_shape_error(client):
    """A too-long list is a *shape* error and must outrank the value bound.

    ``list(range(VOCAB + 1))`` is both over the id cap and out of vocabulary.
    The cap owns that request (``SamplingParams.__post_init__``, pinned by
    ``tests/test_api_server.py:583``): a shape message that silently changed
    into a vocabulary message would be a behaviour change in an existing
    promise.  Drop one id and the same body reaches the vocabulary check --
    which is what makes this a two-sided pin on the ordering.
    """
    capped = client.post(
        "/v1/completions",
        json={"prompt": "w1 w2", "max_tokens": 2, "stop_token_ids": list(range(VOCAB + 1))},
    )
    within = client.post(
        "/v1/completions",
        json={"prompt": "w1 w2", "max_tokens": 2, "stop_token_ids": [VOCAB]},
    )
    assert capped.status_code == within.status_code == 400
    assert "at most" in capped.json()["error"]["message"]
    assert "outside the model vocabulary" not in capped.json()["error"]["message"]
    assert "outside the model vocabulary" in within.json()["error"]["message"]


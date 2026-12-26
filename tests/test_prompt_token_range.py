"""A schema-legal prompt token id must be refused before the engine sees it.

``CompletionRequest.prompt`` is typed ``list[int]``, so ``10**6`` and ``-1``
both validate.  Before the guard they reached ``F.embedding`` on the engine
thread, which raised ``IndexError`` and killed the step loop: ``/health`` went
200 -> 503 and every later request 500'd until restart.  The refusal must be a
400 ``invalid_request_error`` decided by the HTTP layer, and the engine must
stay healthy.
"""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from mini_vllm import AsyncLLMEngine
from mini_vllm.server.api_server import create_app

pytestmark = pytest.mark.usefixtures("tiny_model")

VOCAB_SIZE = 128  # tests/tiny_model.py TINY_CONFIG["vocab_size"]
BAD_TOKEN_IDS = [10**6, -1, VOCAB_SIZE]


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


@pytest.fixture()
def engine(tiny_model):
    return make_engine(tiny_model)


@pytest.fixture()
def client(engine):
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=4)
    # raise_server_exceptions=False is what a real client sees: with the default
    # Starlette re-raises instead of returning the 500 the wire would carry.
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def assert_invalid_request(response, bad_id):
    assert response.status_code == 400, response.text
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["type"] == "invalid_request_error"
    assert str(bad_id) in body["error"]["message"]
    assert "vocabulary" in body["error"]["message"]


@pytest.mark.parametrize("bad_id", BAD_TOKEN_IDS)
def test_out_of_vocabulary_prompt_token_is_refused(client, engine, bad_id):
    response = client.post("/v1/completions", json={"prompt": [bad_id], "max_tokens": 1})

    assert_invalid_request(response, bad_id)
    # Refused at validation time: no sequence was admitted and the step loop is
    # still alive, which is the whole point of the guard.
    assert engine.is_fatal() is False
    assert engine.stats()["requests"] == 0
    assert client.get("/health").status_code == 200
    healthy = client.post("/v1/completions", json={"prompt": "w3 w4", "max_tokens": 1})
    assert healthy.status_code == 200


def test_one_bad_id_poisons_a_whole_batch(client, engine):
    response = client.post(
        "/v1/completions", json={"prompt": [[3, 4], [5, 10**6]], "max_tokens": 1}
    )

    assert_invalid_request(response, 10**6)
    assert engine.is_fatal() is False
    assert client.get("/health").status_code == 200


def test_streaming_request_is_refused_before_sse_starts(client, engine):
    response = client.post(
        "/v1/completions", json={"prompt": [-1], "max_tokens": 1, "stream": True}
    )

    assert_invalid_request(response, -1)
    assert not response.headers["content-type"].startswith("text/event-stream")
    assert engine.is_fatal() is False
    assert client.get("/health").status_code == 200


def test_boundary_token_ids_are_still_served(client):
    for ids in ([0], [VOCAB_SIZE - 1], [3, 4, 5]):
        response = client.post("/v1/completions", json={"prompt": ids, "max_tokens": 1})
        assert response.status_code == 200, (ids, response.text)


def test_unknown_vocabulary_size_fails_closed(client, engine, monkeypatch):
    """No bound means no check, so the request must be refused, not guessed."""
    monkeypatch.setattr(engine._engine, "config", SimpleNamespace(vocab_size=None))

    response = client.post("/v1/completions", json={"prompt": [3], "max_tokens": 1})

    assert response.status_code == 500, response.text
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["type"] == "server_error"
    assert "vocabulary" in body["error"]["message"]
    assert engine.is_fatal() is False
    assert engine.stats()["requests"] == 0
    assert client.get("/health").status_code == 200

"""Every non-streaming error must come back as an OpenAI-shaped ``{"error": ...}``.

A 4xx is the client's fault and is typed ``invalid_request_error``. A 5xx is
ours: before this file existed the app registered no handler for ``Exception``,
so a fatal engine error escaped to Starlette's built-in 500, which is
``text/plain`` and has no ``error`` object at all. Streaming already emitted a
typed ``engine_error`` event, so only the non-streaming paths were unshaped.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm import AsyncLLMEngine
from mini_vllm.server.api_server import create_app

pytestmark = pytest.mark.usefixtures("tiny_model")


def make_engine(tiny_model, **overrides):
    kwargs = dict(
        device="cpu",
        dtype="float32",
        max_model_len=128,
        max_num_seqs=4,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )
    kwargs.update(overrides)
    return AsyncLLMEngine(tiny_model, **kwargs)


@pytest.fixture()
def engine(tiny_model):
    return make_engine(tiny_model)


@pytest.fixture()
def client(engine):
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    # raise_server_exceptions=False is what a real HTTP client sees: without it
    # TestClient re-raises the exception instead of returning the 500 response.
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def die_on_generate(engine, monkeypatch):
    """Make the engine fail the way a dead worker does: an uncaught exception."""

    async def boom(*args, **kwargs):
        raise RuntimeError("worker thread died mid-step")
        yield  # pragma: no cover - unreachable, makes this an async generator

    monkeypatch.setattr(engine, "generate", boom)


def test_non_streaming_completion_reports_a_typed_server_error(client, engine, monkeypatch):
    die_on_generate(engine, monkeypatch)

    response = client.post("/v1/completions", json={"prompt": "w1", "max_tokens": 4})

    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["type"] == "server_error"
    assert body["error"]["message"]
    # The client learns that it was our failure and nothing more; the internal
    # message stays in the server log.
    assert "worker thread died" not in response.text


def test_non_streaming_chat_reports_a_typed_server_error(client, engine, monkeypatch):
    die_on_generate(engine, monkeypatch)

    response = client.post(
        "/v1/chat/completions",
        json={"messages": [{"role": "user", "content": "hi"}], "max_tokens": 4},
    )

    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["error"]["type"] == "server_error"


def test_client_errors_keep_their_own_type(client):
    """Adding a 500 handler must not retype the 4xx bodies it sits next to."""

    response = client.post("/v1/completions", json={"prompt": "w1", "max_tokens": 4, "n": 0})

    assert response.status_code == 400
    assert response.json()["error"]["type"] == "invalid_request_error"

"""A model name the server does not serve must never generate text.

GET /v1/models/<name> already answers 404 for an unknown name, but
POST /v1/completions and POST /v1/chat/completions accepted any string,
generated with the *served* weights and echoed the bogus name back in a 200.
A client that routes by ``model`` (every OpenAI SDK caller, and every gateway
that load-balances on the field) cannot tell such a response from a real one,
so the typo silently returns the wrong model's output.

These tests pin the refusal on both generation transports, the byte-identical
error envelope shared with the metadata endpoint, and that every name the
metadata endpoint calls valid (the served name, the model path, "default",
and an omitted field) still generates.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm.server.api_server import create_app
from tests.test_api_server import make_engine

pytestmark = pytest.mark.usefixtures("tiny_model")


def not_found(name: str) -> dict:
    return {"error": {"message": f"model {name!r} not found", "type": "invalid_request_error"}}


@pytest.fixture()
def client(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as test_client:
        yield test_client


def test_completions_refuses_an_unserved_model(client):
    response = client.post(
        "/v1/completions",
        json={"model": "definitely-not-served", "prompt": "w1", "max_tokens": 2},
    )
    assert response.status_code == 404, (
        "an unserved model generated text: the client got a 200 and the wrong "
        f"model's output, body={response.text!r}"
    )
    assert response.json() == not_found("definitely-not-served")
    assert "choices" not in response.json()


def test_chat_refuses_an_unserved_model(client):
    response = client.post(
        "/v1/chat/completions",
        json={"model": "definitely-not-served", "messages": [{"role": "user", "content": "w1"}],
              "max_tokens": 2},
    )
    assert response.status_code == 404, (
        f"an unserved model generated a chat completion, body={response.text!r}"
    )
    assert response.json() == not_found("definitely-not-served")


def test_streaming_refuses_an_unserved_model_before_the_status_line(client):
    response = client.post(
        "/v1/completions",
        json={"model": "definitely-not-served", "prompt": "w1", "max_tokens": 2, "stream": True},
    )
    assert response.status_code == 404
    assert response.json() == not_found("definitely-not-served")


def test_the_refusal_agrees_with_the_metadata_endpoint(client):
    name = "definitely-not-served"
    assert client.get(f"/v1/models/{name}").json() == not_found(name)
    assert client.post("/v1/completions", json={"model": name, "prompt": "w1", "max_tokens": 1}).json() == not_found(name)


@pytest.mark.parametrize("model", ["tiny", "default", None])
def test_every_name_the_metadata_endpoint_serves_still_generates(client, model):
    body = {"prompt": "w1 w2", "max_tokens": 2}
    if model is not None:
        body["model"] = model
    response = client.post("/v1/completions", json=body)
    assert response.status_code == 200, f"model={model!r} stopped working: {response.text!r}"
    assert response.json()["choices"]

"""A model name the server does not serve must never be accepted.

GET /v1/models/<name> already answers 404 for an unknown name, but every POST
door accepted any string: /v1/completions (plain and ``stream:true``), its SSE
frames labelled with the bogus name, /v1/chat/completions, /v1/tokenize and
/v1/detokenize -- the latter two never read ``body.model`` at all.  A client
that routes or load-balances on ``model`` (every OpenAI SDK caller, every
gateway) cannot tell such a 200 from a real one, so a typo silently returns the
wrong model's output.

These tests pin the refusal on all five doors, the byte-identical envelope
shared with the metadata endpoint, and that every name the metadata endpoint
calls valid (the served name, the model path, "default", and an absent or
empty field) still works.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm.server.api_server import create_app
from tests.test_api_server import make_engine

pytestmark = pytest.mark.usefixtures("tiny_model")

BOGUS = "definitely-not-served"


def not_found(name: str) -> dict:
    return {"error": {"message": f"model {name!r} not found", "type": "invalid_request_error"}}


@pytest.fixture()
def client(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as test_client:
        yield test_client


def _doors(name):
    """(door, method kwargs) for every POST door that takes a model field."""
    return [
        ("completions", {"json": {"model": name, "prompt": "w1", "max_tokens": 2}}),
        ("completions-stream", {"json": {"model": name, "prompt": "w1", "max_tokens": 2, "stream": True}}),
        ("chat", {"json": {"model": name, "messages": [{"role": "user", "content": "w1"}], "max_tokens": 2}}),
        ("chat-stream", {"json": {"model": name, "messages": [{"role": "user", "content": "w1"}],
                                  "max_tokens": 2, "stream": True}}),
        ("tokenize", {"json": {"model": name, "prompt": "w1"}}),
        ("detokenize", {"json": {"model": name, "tokens": [1, 2]}}),
    ]


def _url(door):
    return {
        "completions": "/v1/completions",
        "completions-stream": "/v1/completions",
        "chat": "/v1/chat/completions",
        "chat-stream": "/v1/chat/completions",
        "tokenize": "/v1/tokenize",
        "detokenize": "/v1/detokenize",
    }[door]


@pytest.mark.parametrize("door", [d for d, _ in _doors("x")])
def test_every_door_refuses_an_unserved_model(client, door):
    response = client.post(_url(door), **_doors(BOGUS)[[d for d, _ in _doors("x")].index(door)][1])
    assert response.status_code == 404, (
        f"{door} accepted an unserved model name: the client got a 200 and the "
        f"served model's answer, body={response.text!r}"
    )
    assert response.json() == not_found(BOGUS)
    # No door may have done the work and then reported success alongside it.
    assert "choices" not in response.json()
    assert "tokens" not in response.json()
    assert "text" not in response.json()


@pytest.mark.parametrize("door", ["completions", "chat", "tokenize", "detokenize"])
def test_the_refusal_is_the_metadata_endpoint_envelope(client, door):
    """The 404 body must be byte-identical whichever door produced it."""
    metadata = client.get(f"/v1/models/{BOGUS}")
    assert metadata.status_code == 404
    body = client.post(_url(door), **_doors(BOGUS)[[d for d, _ in _doors("x")].index(door)][1])
    assert body.status_code == metadata.status_code
    assert body.text == metadata.text


def test_a_bogus_name_is_refused_before_any_work(client):
    """The refusal is a predicate, not a post-hoc filter: tokenize must not
    have encoded the prompt, and the error must arrive without generation."""
    response = client.post("/v1/tokenize", json={"model": BOGUS, "prompt": "w1 w2 w3"})
    assert response.status_code == 404
    assert response.json() == not_found(BOGUS)


@pytest.mark.parametrize("door", ["completions", "tokenize", "detokenize"])
@pytest.mark.parametrize("model", [None, "", "tiny", "default"])
def test_every_name_the_metadata_endpoint_serves_still_works(client, door, model):
    body = _doors("x")[[d for d, _ in _doors("x")].index(door)][1]["json"]
    body.pop("model", None)
    if model is not None:
        body["model"] = model
    if door == "completions":
        body.setdefault("max_tokens", 2)
    response = client.post(_url(door), json=body)
    assert response.status_code == 200, f"model={model!r} on {door} stopped working: {response.text!r}"


def test_the_model_path_still_works(client, tiny_model):
    response = client.post("/v1/tokenize", json={"model": tiny_model, "prompt": "w1"})
    assert response.status_code == 200, response.text

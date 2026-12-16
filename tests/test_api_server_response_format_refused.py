"""A ``response_format`` request must be refused, not silently ignored.

``response_format`` is a *shape* request: ``{"type": "json_object"}`` tells the
caller that ``choices[i].message.content`` is JSON and can be handed straight to
``json.loads``.  The server has no grammar, schema or guided-decoding sampler --
the string appeared nowhere in ``mini_vllm`` -- so ``extra="allow"`` absorbed it
and dropped it, and the answer was a 200 carrying free text.

Same shape as ``echo``, ``suffix``, ``tools``, ``logit_bias`` and ``logprobs``:
a 200 whose body is not what the request asked for, with no field saying so.  It
gets the same typed ``400 invalid_request_error``.

The honest discount is worth writing down, because it is why this one sat in the
queue longer than the others: unlike ``logprobs``, this lie is *detectable* on
the client -- the first ``json.loads`` raises -- so the 400 buys clarity and a
correct error at the edge, not the removal of a silent corruption.

``response_format: null`` (and an absent key) keep today's byte-identical 200:
an SDK can send ``null`` merely because the parameter was touched, and ``null``
asks for nothing.  The field is only on the chat model: ``/v1/completions`` has
no JSON mode in the OpenAI schema, so there is nothing to refuse there.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm.server.api_server import create_app
from tests.test_api_server import make_engine

pytestmark = pytest.mark.usefixtures("tiny_model")

_PROMPT = "w3 w4 w5 w6"


@pytest.fixture(scope="module")
def client(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as test_client:
        yield test_client


def _chat(client, **extra):
    payload = {"messages": [{"role": "user", "content": _PROMPT}], "max_tokens": 4,
               "temperature": 0.0, **extra}
    return client.post("/v1/chat/completions", json=payload)


def _body_without_id(response):
    """Compare bodies exactly, minus the per-request id."""
    return {k: v for k, v in response.json().items() if k != "id"}


@pytest.mark.parametrize(
    "value",
    [
        {"type": "json_object"},
        {"type": "json_schema", "json_schema": {"name": "x", "schema": {"type": "object"}}},
        {"type": "text"},
        "json_object",
        {"type": "nonsense-type"},
    ],
    ids=["json-object", "json-schema", "text", "bare-string", "unknown-type"],
)
def test_response_format_is_refused_with_a_typed_400(client, value):
    response = _chat(client, response_format=value)
    assert response.status_code == 400, response.text
    body = response.json()
    assert body["error"]["type"] == "invalid_request_error"
    assert "response_format" in body["error"]["message"]


def test_absent_response_format_still_gets_the_unchanged_200(client):
    response = _chat(client)
    assert response.status_code == 200, response.text
    choices = response.json()["choices"]
    assert len(choices) == 1
    assert choices[0]["message"]["role"] == "assistant"


def test_null_response_format_is_not_a_request(client):
    """``null`` asks for nothing, so the 200 must be byte-identical to absent."""
    absent = _chat(client)
    explicit_null = _chat(client, response_format=None)
    assert explicit_null.status_code == absent.status_code == 200
    assert _body_without_id(explicit_null) == _body_without_id(absent)


def test_completions_does_not_declare_response_format(client):
    """The field lives on the chat model only; completions must keep its 200.

    ``/v1/completions`` has no JSON mode in the OpenAI schema, so a client that
    sends the key there is out of contract, not asking for JSON -- refusing it
    would be inventing a requirement.  ``extra="allow"`` keeps accepting it.
    """
    response = client.post(
        "/v1/completions",
        json={"prompt": _PROMPT, "max_tokens": 4, "temperature": 0.0,
              "response_format": {"type": "json_object"}},
    )
    assert response.status_code == 200, response.text

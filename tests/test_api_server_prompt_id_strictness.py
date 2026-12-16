"""A prompt token id must be the integer the caller sent, or be refused.

``CompletionRequest.prompt`` is a pydantic union (``str | list[str] |
list[int] | list[list[int]]``) parsed in lax mode, so a JSON float with an
integral value and a JSON boolean are silently rewritten into *different* token
ids before any route code runs: ``[1.0, 2.0]`` is served exactly as ``[1, 2]``
and ``[True, False]`` exactly as ``[1, 0]``.  The engine, handed the same
payload, refuses it (``Sequence`` says "prompt token id 1.0 (float) is not an
integer"), so the same input has two answers depending on the transport.

These tests pin the strict reading on ``/v1/completions``: only non-bool Python
ints are accepted as ids, a refused payload names the offending value and its
index instead of blaming ``prompt.str``, and every legitimate spelling -- int
ids, a batch of int lists, one string, a batch of strings, a tokenizer-encoded
string prompt -- keeps working.
"""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from mini_vllm.server.api_server import create_app
from mini_vllm.server.protocol import CompletionRequest
from tests.test_api_server import make_engine

pytestmark = pytest.mark.usefixtures("tiny_model")


@pytest.fixture(scope="module")
def client(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as test_client:
        yield test_client


def complete(client, prompt, **extra):
    payload = {"model": "tiny", "prompt": prompt, "temperature": 0.0, "max_tokens": 5}
    payload.update(extra)
    return client.post("/v1/completions", json=payload)


def message_of(response):
    """The ``error.message`` string of a refusal envelope."""
    body = response.json()
    assert "error" in body, body
    return body["error"]["message"]


# --------------------------------------------------------------------------
# red-first: the two spellings the union silently rewrites are refused
# --------------------------------------------------------------------------


def test_integral_float_ids_are_refused(client):
    """[1.0, 2.0] must not be served as [1, 2]."""
    response = complete(client, [1.0, 2.0])
    assert response.status_code == 400, (response.status_code, response.text)
    message = message_of(response)
    assert "integer" in message
    assert "1.0" in message
    assert "[0]" in message


def test_boolean_ids_are_refused(client):
    """[True, False] must not be served as [1, 0]."""
    response = complete(client, [True, False])
    assert response.status_code == 400, (response.status_code, response.text)
    message = message_of(response)
    assert "integer" in message
    assert "True" in message


def test_fractional_id_names_the_id_not_the_string_alternative(client):
    """[1.5] fails the union today; the refusal must point at the id list."""
    response = complete(client, [1.5])
    assert response.status_code == 400
    message = message_of(response)
    assert "1.5" in message
    assert "integer" in message
    assert "prompt.str" not in message


def test_batched_float_ids_are_refused(client):
    """A batch member gets the same strictness as a flat list."""
    response = complete(client, [[1.0], [2.0]])
    assert response.status_code == 400, (response.status_code, response.text)
    message = message_of(response)
    assert "1.0" in message
    assert "integer" in message


def test_refusal_happens_before_the_streaming_status_line(client):
    """A coerced id is refused on the streaming transport too (400, not SSE)."""
    response = complete(client, [1.0, 2.0], stream=True)
    assert response.status_code == 400
    assert "integer" in message_of(response)


# --------------------------------------------------------------------------
# green guards: every legitimate spelling keeps its behaviour
# --------------------------------------------------------------------------


def test_integer_ids_still_serve(client):
    response = complete(client, [1, 2])
    assert response.status_code == 200, response.text
    assert response.json()["choices"][0]["text"] != ""


def test_integer_id_batch_still_serves(client):
    response = complete(client, [[1, 2], [3, 4]])
    assert response.status_code == 200, response.text
    assert len(response.json()["choices"]) == 2


def test_string_prompt_still_serves(client):
    response = complete(client, "w3 w4 w5 w6")
    assert response.status_code == 200, response.text


def test_string_prompt_batch_still_serves(client):
    response = complete(client, ["w3 w4", "w5 w6"])
    assert response.status_code == 200, response.text
    assert len(response.json()["choices"]) == 2


# --------------------------------------------------------------------------
# the refusal is a schema property, not a route special case
# --------------------------------------------------------------------------


def test_schema_accepts_int_ids():
    assert CompletionRequest(prompt=[1, 2]).prompt == [1, 2]
    assert CompletionRequest(prompt=[[1, 2], [3]]).prompt == [[1, 2], [3]]


def test_schema_accepts_strings():
    assert CompletionRequest(prompt=["a", "b"]).prompt == ["a", "b"]
    assert CompletionRequest(prompt="a b").prompt == "a b"


def test_schema_refuses_coerced_ids():
    for bad in ([1.0], [True], [[1.0]], [1, 2.5]):
        with pytest.raises(ValidationError) as caught:
            CompletionRequest(prompt=bad)
        assert "integer" in str(caught.value)

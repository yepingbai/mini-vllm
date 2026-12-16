"""A ``stop_token_ids`` entry must be the integer the caller sent, or be refused.

``CompletionRequest.stop_token_ids`` and ``ChatCompletionRequest.stop_token_ids``
are ``list[int] | None`` parsed by pydantic in lax mode, so the wire type is
rewritten *before* any route code runs: ``[True]`` is served as ``[1]``,
``["5"]`` as ``[5]`` and ``[1.0]`` as ``[1]``.  The caller asked to stop on a
value it never named -- token id 1 in the boolean case -- and the answer says
``finish_reason="stop"`` with no trace of the substitution.

The engine already refuses this (``sampling_params.py``: "stop_token_ids
entries must be integers, got True (bool)"), but that guard sits *behind* the
schema, so an HTTP caller can never reach it, and the sibling token-id field
``prompt`` says the same thing one layer up.  These tests pin the strict
reading on both text endpoints: a refused payload is a typed ``400`` whose
message names ``stop_token_ids``, the offending value and its index, while every
legitimate spelling -- int ids, an empty list, numpy integers -- keeps working.
"""

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from mini_vllm.server.api_server import create_app
from mini_vllm.server.protocol import ChatCompletionRequest, CompletionRequest
from tests.test_api_server import make_engine

pytestmark = pytest.mark.usefixtures("tiny_model")


@pytest.fixture(scope="module")
def client(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as test_client:
        yield test_client


def complete(client, **extra):
    payload = {"model": "tiny", "prompt": "w3 w4 w5", "temperature": 0.0, "max_tokens": 5}
    payload.update(extra)
    return client.post("/v1/completions", json=payload)


def chat(client, **extra):
    payload = {
        "model": "tiny",
        "messages": [{"role": "user", "content": "w3 w4 w5"}],
        "temperature": 0.0,
        "max_tokens": 5,
    }
    payload.update(extra)
    return client.post("/v1/chat/completions", json=payload)


def message_of(response):
    """The ``error.message`` string of a refusal envelope."""
    body = response.json()
    assert "error" in body, body
    return body["error"]["message"]


# --------------------------------------------------------------------------
# red-first: the three spellings lax mode silently rewrites are refused
# --------------------------------------------------------------------------


def test_bool_stop_id_is_refused(client):
    """``stop_token_ids: [true]`` must not be served as ``[1]``."""
    response = complete(client, stop_token_ids=[True])
    assert response.status_code == 400, (response.status_code, response.text)
    message = message_of(response)
    assert "stop_token_ids" in message
    assert "integer" in message
    assert "True" in message and "bool" in message
    assert "[0]" in message


def test_string_stop_id_is_refused(client):
    """``stop_token_ids: ["5"]`` must not be served as ``[5]``."""
    response = complete(client, stop_token_ids=["5"])
    assert response.status_code == 400, (response.status_code, response.text)
    message = message_of(response)
    assert "stop_token_ids" in message
    assert "'5'" in message or '"5"' in message
    assert "str" in message
    assert "[0]" in message


def test_integral_float_stop_id_is_refused(client):
    """``stop_token_ids: [5.0]`` must not be served as ``[5]``."""
    response = complete(client, stop_token_ids=[5.0])
    assert response.status_code == 400, (response.status_code, response.text)
    message = message_of(response)
    assert "stop_token_ids" in message
    assert "5.0" in message and "float" in message


def test_chat_bool_stop_id_is_refused(client):
    """The chat endpoint carries the same field and the same rewrite."""
    response = chat(client, stop_token_ids=[True])
    assert response.status_code == 400, (response.status_code, response.text)
    message = message_of(response)
    assert "stop_token_ids" in message
    assert "True" in message and "bool" in message


def test_chat_string_stop_id_is_refused(client):
    response = chat(client, stop_token_ids=["5"])
    assert response.status_code == 400, (response.status_code, response.text)
    assert "stop_token_ids" in message_of(response)


def test_one_bad_entry_among_good_ones_names_its_index(client):
    """A list is refused as a whole, and the message points at the bad slot."""
    response = complete(client, stop_token_ids=[7, False])
    assert response.status_code == 400, (response.status_code, response.text)
    message = message_of(response)
    assert "[1]" in message, message
    assert "False" in message


# --------------------------------------------------------------------------
# green guards: the legitimate spellings still work
# --------------------------------------------------------------------------


def test_int_stop_ids_are_served(client):
    """Integral ids are untouched by the strictness."""
    response = complete(client, stop_token_ids=[5])
    assert response.status_code == 200, response.text
    assert "choices" in response.json()


def test_empty_stop_ids_stay_free(client):
    """An empty list means "stop on nothing" and must not pay a 400."""
    response = complete(client, stop_token_ids=[])
    assert response.status_code == 200, response.text


def test_numpy_stop_ids_survive_the_schema():
    """numpy integers are ``numbers.Integral`` and keep working (JSON cannot carry them)."""
    request = CompletionRequest(prompt="x", stop_token_ids=[np.int64(5), np.int32(6)])
    assert request.stop_token_ids == [5, 6]
    assert all(type(entry) is int for entry in request.stop_token_ids)


def test_absent_stop_ids_stay_none(client):
    """Not sending the field keeps its ``None`` meaning."""
    assert complete(client).status_code == 200
    assert complete(client, stop_token_ids=None).status_code == 200


# --------------------------------------------------------------------------
# schema level: the same refusal without going through HTTP
# --------------------------------------------------------------------------


def test_model_refuses_bool_without_http():
    with pytest.raises(ValidationError) as caught:
        CompletionRequest(prompt="x", stop_token_ids=[True])
    assert "stop_token_ids" in str(caught.value)


def test_chat_model_refuses_string_without_http():
    with pytest.raises(ValidationError) as caught:
        ChatCompletionRequest(messages=[{"role": "user", "content": "x"}], stop_token_ids=["5"])
    assert "stop_token_ids" in str(caught.value)


def test_other_fields_keep_their_lax_reading():
    """Only the id list is strict: an integral ``top_k`` float still coerces.

    This is deliberate -- ``top_k``/``max_tokens`` are counts, not token ids,
    and closing them is a separate unit.
    """
    assert CompletionRequest(prompt="x", top_k=5.0).top_k == 5

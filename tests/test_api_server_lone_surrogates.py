"""Request text that Python cannot UTF-8-encode is a client error, not a 500.

A JSON body may carry an unpaired UTF-16 surrogate (``"\ud800"``): Python's
``json.loads`` accepts the escape and produces a ``str`` containing a lone
surrogate, so pydantic -- which only checks the type -- admits it.  The HF
fast tokenizer cannot encode such a string at all; it raises ``TypeError``
("TextEncodeInput must be ...").  ``TypeError`` is not a ``ValueError``, so the
400 handler never fires and the catch-all handler answers ``500
{"error": {"message": "internal server error", "type": "server_error"}}``.

That turns a permanently-failing request body into a retryable-looking server
error: every OpenAI client retries a 5xx with backoff, and README.md documents
that invalid parameters answer 400.  The contract pinned here is the narrow
one -- the text handed to the tokenizer must be UTF-8-encodable -- so valid
non-BMP text (a real emoji) must keep answering 200 byte-for-byte as before.
"""

import json

import pytest
from fastapi.testclient import TestClient

from mini_vllm.server.api_server import create_app
from tests.test_api_server import make_engine

pytestmark = pytest.mark.usefixtures("tiny_model")

#: A lone high surrogate, a lone low surrogate, and a truncated astral pair
#: (what JavaScript's JSON.stringify emits for half an emoji).
LONE_SURROGATES = ["\ud800", "\udc00", "hi \ud83d"]

#: A real non-BMP character.  Its UTF-8 encoding is 4 bytes; it must not be
#: caught by the guard.
VALID_ASTRAL = "\U0001F600"


@pytest.fixture(scope="module")
def client(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def _post(client, path, body, raw=None):
    """POST a JSON body, optionally as pre-serialised raw bytes.

    A lone surrogate cannot be sent as UTF-8, so the body is serialised with
    ``json.dumps`` and sent as ASCII text: the escape ``"\ud800"`` is then what
    travels on the wire, which is exactly what a JavaScript client produces.
    """
    payload = raw if raw is not None else json.dumps(body)
    return client.post(path, content=payload, headers={"content-type": "application/json"})


def _error_body(response):
    body = response.json()
    assert set(body) == {"error"}, body
    assert set(body["error"]) >= {"message", "type"}, body
    return body["error"]


@pytest.mark.parametrize("bad", LONE_SURROGATES)
def test_completions_refuses_lone_surrogate_with_400(client, bad):
    response = _post(client, "/v1/completions", {"prompt": bad, "max_tokens": 1})
    assert response.status_code == 400
    error = _error_body(response)
    assert error["type"] == "invalid_request_error"
    # The message must name the problem, not a generic "bad request": the
    # traceback that used to carry this information is gone.
    assert "surrogate" in error["message"].lower() or "utf-8" in error["message"].lower()


def test_completions_refuses_lone_surrogate_in_a_batch(client):
    response = _post(client, "/v1/completions", {"prompt": ["w3 w4", "\ud800"], "max_tokens": 1})
    assert response.status_code == 400
    assert _error_body(response)["type"] == "invalid_request_error"


def test_completions_refuses_lone_surrogate_with_stream_before_any_sse(client):
    response = _post(
        client, "/v1/completions", {"prompt": "\ud800", "max_tokens": 1, "stream": True}
    )
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/json")


def test_chat_refuses_lone_surrogate_in_content(client):
    response = _post(
        client,
        "/v1/chat/completions",
        {"messages": [{"role": "user", "content": "\ud800"}], "max_tokens": 1},
    )
    assert response.status_code == 400
    assert _error_body(response)["type"] == "invalid_request_error"


def test_chat_refuses_lone_surrogate_in_a_content_part(client):
    response = _post(
        client,
        "/v1/chat/completions",
        {
            "messages": [
                {"role": "user", "content": [{"type": "text", "text": "\ud800"}]},
            ],
            "max_tokens": 1,
        },
    )
    assert response.status_code == 400
    assert _error_body(response)["type"] == "invalid_request_error"


def test_tokenize_refuses_lone_surrogate_both_shapes(client):
    single = _post(client, "/v1/tokenize", {"prompt": "\ud800"})
    assert single.status_code == 400
    assert _error_body(single)["type"] == "invalid_request_error"
    batch = _post(client, "/v1/tokenize", {"prompt": ["w3", "\ud800"]})
    assert batch.status_code == 400
    assert _error_body(batch)["type"] == "invalid_request_error"


def test_valid_non_bmp_text_still_succeeds(client):
    """The guard must be tight: a real emoji is encodable and stays a 200."""
    tokenized = _post(client, "/v1/tokenize", {"prompt": VALID_ASTRAL})
    assert tokenized.status_code == 200
    completed = _post(client, "/v1/completions", {"prompt": VALID_ASTRAL, "max_tokens": 1})
    assert completed.status_code == 200
    assert completed.json()["choices"][0]["text"]

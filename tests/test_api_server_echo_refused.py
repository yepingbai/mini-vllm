"""``echo: true`` must be refused, not silently ignored.

``CompletionRequest`` is ``extra="allow"`` so that real OpenAI clients can send
parameters this server does not implement (``presence_penalty``,
``logit_bias``, ...) without a 422.  ``echo`` fell into that hole: it was not a
declared field, so ``{"echo": true}`` was accepted as an unknown extra, the
request ran, and the response came back 200 with ``choices[i].text`` holding
the *completion only*.  A scoring client that concatenates prompt + completion
-- which is the entire reason ``echo`` exists -- therefore scored half a body
and could not tell.

This server does not implement ``echo``.  Re-emitting the prompt is not free:
the prompt may be a token-id list, and the only decode available here is
``tokenizer.decode(..., skip_special_tokens=...)``, which would hand back
different bytes than the client sent; and a streamed ``echo`` would have to
seed the first delta of every choice, i.e. touch the SSE payload shape that
this cycle must not disturb.  So the honest contract is a typed
``400 invalid_request_error``, the same shape ``_refuse_unreachable_stop_ids``
and ``_refuse_fatal_stream`` already use for input that cannot be served.

Measured before the fix, on the tiny fixture with ``temperature=0`` and
``max_tokens=4``: ``echo=true``, ``echo=false`` and an absent key all returned
200 with the identical ``choices[0].text``; the streamed form's first chunk was
already the completion token, with no prompt delta anywhere.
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


def _completion(client, **extra):
    payload = {"prompt": _PROMPT, "max_tokens": 4, "temperature": 0.0, **extra}
    return client.post("/v1/completions", json=payload)


def test_echo_true_is_refused_with_typed_400(client):
    """RED before the fix: this was a 200 carrying a prompt-less body."""
    response = _completion(client, echo=True)

    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["type"] == "invalid_request_error"
    assert "echo" in error["message"]


def test_streamed_echo_true_is_refused_before_the_status_line(client):
    """A refusal must not commit a 200 (or an empty SSE body) first."""
    payload = {"prompt": _PROMPT, "max_tokens": 4, "temperature": 0.0, "echo": True, "stream": True}
    with client.stream("POST", "/v1/completions", json=payload) as response:
        assert response.status_code == 400, response.read()
        assert response.headers.get("content-type", "").startswith("application/json")
        body = response.read()

    assert b"data:" not in body
    assert b"[DONE]" not in body


def test_echo_false_is_byte_identical_to_an_absent_key(client):
    """Declaring the field must not change any non-echo response."""
    base = _completion(client)
    explicit_false = _completion(client, echo=False)

    assert base.status_code == 200, base.text
    assert explicit_false.status_code == 200, explicit_false.text
    # ``id`` is a fresh ``cmpl-<uuid4>`` per request, so compare the body with
    # that one generated key removed and everything else exact.
    left = {k: v for k, v in base.json().items() if k != "id"}
    right = {k: v for k, v in explicit_false.json().items() if k != "id"}
    assert right == left


def test_unknown_extras_are_still_accepted(client):
    """``extra="allow"`` is load-bearing; the fix must not tighten it."""
    response = _completion(client, presence_penalty=0.5)

    assert response.status_code == 200, response.text


def test_logprobs_is_out_of_scope_and_stays_null(client):
    """This unit is one field; ``logprobs`` keeps today's (also silent) shape."""
    response = _completion(client, logprobs=3)

    assert response.status_code == 200, response.text
    assert response.json()["choices"][0]["logprobs"] is None

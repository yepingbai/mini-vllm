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


def test_logprobs_is_refused_with_a_typed_400(client):
    """``logprobs`` is a response-shape request, not a no-op knob.

    This test used to pin the *opposite* contract (200 with
    ``choices[0].logprobs is None``) under the name
    ``test_logprobs_is_out_of_scope_and_stays_null``.  That pin was recording
    the defect: the caller asked for per-token distributions, the server has no
    logits exposure at all, and every choice carries a hard-coded
    ``"logprobs": None`` (:718 non-streaming, :784 SSE).  A 200 whose body says
    "no probabilities available" for the very tokens the request named is the
    same silent half-answer that ``echo``/``suffix``/``tools``/``logit_bias``
    were each already refused for, so ``logprobs`` now gets the same typed 400.
    """
    response = _completion(client, logprobs=3)

    assert response.status_code == 400, response.text
    assert "logprobs" in response.json()["error"]["message"]


def test_logprobs_zero_is_a_request_on_the_completions_endpoint(client):
    """Asymmetry guard: on completions ``logprobs=0`` means "the chosen token's
    own logprob", so it is a request and must be refused too.

    Chat's ``logprobs`` is a boolean whose documented default is ``false``, and
    an SDK may send that default merely because the parameter was touched, so
    the chat guard is truthiness.  The two endpoints have different contracts
    and the shared helper takes a ``zero_is_request`` flag; this pins the
    completions half so a later "simplify" to one guard cannot silently start
    refusing chat's ``logprobs: false`` or stop refusing completions' ``0``.
    """
    response = _completion(client, logprobs=0)

    assert response.status_code == 400, response.text


def test_absent_logprobs_still_gets_the_unchanged_200(client):
    """The refusal must not tighten ``extra="allow"`` or the default path."""
    response = _completion(client)

    assert response.status_code == 200, response.text
    assert response.json()["choices"][0]["logprobs"] is None

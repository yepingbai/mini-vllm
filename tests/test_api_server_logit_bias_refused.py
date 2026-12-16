"""A non-empty ``logit_bias`` must be refused, not silently ignored.

``logit_bias`` is the one request field whose whole purpose is a *veto*: a
``-100`` entry means "never emit this token".  The server has no logits
processor -- the field was absent from ``_build_sampling_params`` and the
string appeared nowhere else in ``mini_vllm`` -- so ``extra="allow"`` absorbed
it and dropped it.  Measured on the tiny fixture before the fix, with
``temperature=0`` and ``max_tokens=6``: banning the token the model actually
emits (``{"62": -100.0}``) still returned that token as
``choices[0].text``, with a body byte-identical to the same request without a
bias and ``finish_reason="length"``.  Out-of-vocabulary and negative ids
behaved the same way, and every one of them was a 200.

That is the same shape as ``echo`` (130743), ``suffix`` (133217) and
``tools`` (134905): a 200 whose body is not what the request asked for, with
no field in the response saying so.  It gets the same answer, a typed ``400
invalid_request_error``, because the alternative -- honouring the field --
would need a logits processor this engine does not have.

``logit_bias: {}`` and ``logit_bias: null`` stay accepted and byte-identical:
an SDK can send an empty map merely because the parameter was touched, and an
empty map expresses no constraint.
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


def _chat(client, **extra):
    payload = {"messages": [{"role": "user", "content": _PROMPT}], "max_tokens": 4,
               "temperature": 0.0, **extra}
    return client.post("/v1/chat/completions", json=payload)


def _body_without_id(response):
    """Compare bodies exactly, minus the per-request ``cmpl-<uuid4>`` id."""
    return {k: v for k, v in response.json().items() if k != "id"}


@pytest.mark.parametrize(
    "bias",
    [
        {"62": -100.0},        # a valid in-vocabulary veto
        {"999999": -100.0},    # out-of-vocabulary id
        {"-5": -100.0},        # negative id
        {"62": 100.0},         # a hard preference, not just a veto
    ],
)
def test_completion_logit_bias_is_refused_with_typed_400(client, bias):
    """RED before the fix: each of these was a 200 with the unconstrained body."""
    response = _completion(client, logit_bias=bias)

    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["type"] == "invalid_request_error"
    assert "logit_bias" in error["message"]


def test_chat_logit_bias_is_refused_with_typed_400(client):
    response = _chat(client, logit_bias={"62": -100.0})

    assert response.status_code == 400, response.text
    assert response.json()["error"]["type"] == "invalid_request_error"
    assert "logit_bias" in response.json()["error"]["message"]


def test_streamed_logit_bias_is_refused_before_the_status_line(client):
    """A refusal must not commit a 200 (or an empty SSE body) first."""
    payload = {"prompt": _PROMPT, "max_tokens": 4, "temperature": 0.0,
               "logit_bias": {"62": -100.0}, "stream": True}
    with client.stream("POST", "/v1/completions", json=payload) as response:
        assert response.status_code == 400, response.read()
        assert response.headers.get("content-type", "").startswith("application/json")
        body = response.read()

    assert b"data:" not in body
    assert b"[DONE]" not in body


@pytest.mark.parametrize("empty", [{}, {"logit_bias": None}, {"logit_bias": {}}])
def test_empty_or_absent_logit_bias_is_byte_identical(client, empty):
    """Declaring the field must not change any non-refused response."""
    base = _completion(client)
    other = _completion(client, **empty)

    assert base.status_code == 200, base.text
    assert other.status_code == 200, other.text
    assert _body_without_id(other) == _body_without_id(base)


def test_chat_without_logit_bias_is_unchanged(client):
    """The chat path gains one falsy-field check and nothing else."""
    response = _chat(client)

    assert response.status_code == 200, response.text
    assert response.json()["choices"][0]["message"]["role"] == "assistant"


def test_unknown_extras_are_still_accepted(client):
    """``extra="allow"`` is load-bearing; the fix must not tighten it."""
    base = _body_without_id(_completion(client))
    for extra in ({"presence_penalty": 0.5}, {"best_of": 3}, {"logit_bias": {}}):
        response = _completion(client, **extra)
        assert response.status_code == 200, (extra, response.text)
        assert _body_without_id(response) == base


def test_sibling_refusals_are_not_disturbed(client):
    """echo / suffix / tools keep their typed 400s, and do not shadow each other."""
    echo = _completion(client, echo=True)
    assert echo.status_code == 400 and "echo" in echo.json()["error"]["message"]

    suffix = _completion(client, suffix="XX")
    assert suffix.status_code == 400 and "suffix" in suffix.json()["error"]["message"]

    tools = _chat(client, tools=[{"type": "function",
                                 "function": {"name": "f", "parameters": {}}}])
    assert tools.status_code == 400 and "tool-calling" in tools.json()["error"]["message"]

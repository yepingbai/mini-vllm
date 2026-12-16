"""A non-empty ``suffix`` must be refused, not silently ignored.

``CompletionRequest`` is ``extra="allow"`` so that real OpenAI clients can send
parameters this server does not implement (``presence_penalty``,
``logit_bias``, ``best_of``, ...) without a 422.  ``suffix`` fell into that
hole: it was not a declared field, so ``{"suffix": "XX"}`` was accepted as an
unknown extra, the request generated a plain continuation, and the response
came back 200 with ``choices[i].text`` byte-identical to the same request
without a suffix.

``suffix`` is not a quality knob like ``best_of``: it is OpenAI's
fill-in-the-middle contract, where the returned text is the text *inserted
between* ``prompt`` and ``suffix`` and the caller assembles
``prompt + text + suffix``.  A continuation generated without ever seeing the
suffix, glued in front of it, is a document whose body can duplicate or
contradict the text it is joined to -- and no field in the response tells the
caller that its infill was never conditioned on the suffix.  That is the same
shape as ``echo`` (a 200 whose body is not what the request asked for), so it
gets the same answer: a typed ``400 invalid_request_error``.

Measured before the fix, on the tiny fixture with ``temperature=0`` and
``max_tokens=4``: ``suffix="XX"``, ``best_of=3``, ``logit_bias={}`` and
``presence_penalty=0.5`` all returned 200 with the baseline body, and the
fill-in-the-middle case (prompt ``def f():\\n    ``, suffix
``\\n    return 1``) returned the same text as the request without a suffix.
``best_of`` and every other unknown extra stay accepted and ignored: the
returned choice is still a valid sample of the requested distribution, so
ignoring it does not mis-compose the caller's artifact.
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


def _body_without_id(response):
    """Compare bodies exactly, minus the per-request ``cmpl-<uuid4>`` id."""
    return {k: v for k, v in response.json().items() if k != "id"}


def test_suffix_is_refused_with_typed_400(client):
    """RED before the fix: this was a 200 whose text ignored the suffix."""
    response = _completion(client, suffix="XX")

    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["type"] == "invalid_request_error"
    assert "suffix" in error["message"]


def test_streamed_suffix_is_refused_before_the_status_line(client):
    """A refusal must not commit a 200 (or an empty SSE body) first."""
    payload = {"prompt": _PROMPT, "max_tokens": 4, "temperature": 0.0,
               "suffix": "XX", "stream": True}
    with client.stream("POST", "/v1/completions", json=payload) as response:
        assert response.status_code == 400, response.read()
        assert response.headers.get("content-type", "").startswith("application/json")
        body = response.read()

    assert b"data:" not in body
    assert b"[DONE]" not in body


def test_fill_in_the_middle_prompt_is_refused(client):
    """The FIM case is the reason the field exists; it was the same 200 lie."""
    response = _completion(client, prompt="def f():\n    ", suffix="\n    return 1")

    assert response.status_code == 400, response.text
    assert "suffix" in response.json()["error"]["message"]


@pytest.mark.parametrize("empty", [{}, {"suffix": ""}, {"suffix": None}])
def test_empty_or_absent_suffix_is_byte_identical(client, empty):
    """Declaring the field must not change any non-refused response."""
    base = _completion(client)
    other = _completion(client, **empty)

    assert base.status_code == 200, base.text
    assert other.status_code == 200, other.text
    assert _body_without_id(other) == _body_without_id(base)


def test_unknown_extras_are_still_accepted(client):
    """``extra="allow"`` is load-bearing; the fix must not tighten it."""
    for extra in ({"presence_penalty": 0.5}, {"logit_bias": {}}, {"best_of": 3}):
        response = _completion(client, **extra)
        assert response.status_code == 200, (extra, response.text)
        assert _body_without_id(response) == _body_without_id(_completion(client))


def test_multiple_completions_stay_at_n_choices(client):
    """``best_of`` never drove the candidate count; ``n`` does, and still does."""
    response = _completion(client, n=2, best_of=3)

    assert response.status_code == 200, response.text
    assert len(response.json()["choices"]) == 2


def test_echo_refusal_is_not_disturbed(client):
    """The sibling unit (cycle 130743) keeps its typed 400."""
    response = _completion(client, echo=True)

    assert response.status_code == 400, response.text
    assert "echo" in response.json()["error"]["message"]

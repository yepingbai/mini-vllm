"""Unsupported generation options are refused, not silently dropped.

``protocol.py`` sets ``model_config = ConfigDict(extra="allow")`` so that a
client's unknown parameter is tolerated rather than reported.  That leniency is
deliberate for harmless fields (``top_k``, ``min_tokens``), but it makes three
options *silently wrong*: ``logprobs``, ``top_logprobs`` and ``echo`` are
accepted, dropped, and answered with a 200 whose body says ``"logprobs": null``
and whose ``text`` never contains the prompt -- indistinguishable from "the
server was asked for nothing".  A client that parses logprobs cannot tell the
difference between "this model produced no logprobs" and "this server ignored
my request".

The fix declares the three fields (so they can be *seen*) and refuses them in
the handler, before any ``StreamingResponse`` is constructed, for the same
reason ``_refuse_fatal_stream`` exists: one 400 envelope on both transports,
never a 200 SSE whose first frame already denied the request.

These tests pin the refusal, the falsy spellings that must stay accepted, and
the leniency that must not move.
"""

import json

import pytest
from fastapi.testclient import TestClient

from mini_vllm.server.api_server import create_app
from tests.test_api_server import make_engine

pytestmark = pytest.mark.usefixtures("tiny_model")

HEALTHY_PROMPT = "w3 w4 w5 w6 w7 w8 w9 w10 w11 w12"
CHAT_BODY = {"messages": [{"role": "user", "content": "w3 w4"}]}


def error_bytes(message: str) -> bytes:
    """The envelope an HTTPException(detail=message) renders to."""
    return json.dumps(
        {"error": {"message": message, "type": "invalid_request_error"}},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


LOGPROBS_MSG = (
    "logprobs is not supported: this server does not compute token log "
    "probabilities, so logprobs must be null or omitted"
)
CHAT_LOGPROBS_MSG = (
    "logprobs is not supported: this server does not compute token "
    "log probabilities, so logprobs must be false, null or omitted"
)
TOP_LOGPROBS_MSG = (
    "top_logprobs is not supported: this server does not compute "
    "token log probabilities; omit the parameter"
)
ECHO_MSG = "echo is not supported: only the generated text is returned"


@pytest.fixture(scope="module")
def client(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as test_client:
        yield test_client


def assert_refusal(response, message: str, label: str) -> None:
    """The one refusal shape: a real JSON 400 with no SSE frame at all."""
    body = response.content
    assert response.status_code == 400, (label, response.status_code, body[:400])
    assert response.headers["content-type"].startswith("application/json"), (
        label,
        response.headers["content-type"],
    )
    assert body == error_bytes(message), (label, body)
    assert b"data:" not in body, (label, body)
    assert b"[DONE]" not in body, (label, body)


def post_completion(client, **extra):
    payload = {"prompt": HEALTHY_PROMPT, "max_tokens": 2, **extra}
    return client.post("/v1/completions", json=payload)


def post_chat(client, **extra):
    payload = {**CHAT_BODY, "max_tokens": 2, **extra}
    return client.post("/v1/chat/completions", json=payload)


# --------------------------------------------------------------------------- #
# T1 -- /v1/completions logprobs: refused on both transports, including the
#       ``0`` spelling that only asks for the chosen token's own logprob.
# --------------------------------------------------------------------------- #
def test_completion_logprobs_is_refused_on_both_transports(client):
    for logprobs in (5, 0):
        for stream in (False, True):
            response = post_completion(client, logprobs=logprobs, stream=stream)
            assert_refusal(response, LOGPROBS_MSG, f"logprobs={logprobs} stream={stream}")


# --------------------------------------------------------------------------- #
# T2 -- echo: refused when true, accepted when false (it is a real OpenAI
#       default, so ``false`` must not become an error).
# --------------------------------------------------------------------------- #
def test_completion_echo_is_refused_on_both_transports(client):
    for stream in (False, True):
        response = post_completion(client, echo=True, stream=stream)
        assert_refusal(response, ECHO_MSG, f"echo=true stream={stream}")
    for stream in (False, True):
        assert post_completion(client, echo=False, stream=stream).status_code == 200


# --------------------------------------------------------------------------- #
# T3 -- the chat door: logprobs (bool) and top_logprobs.
# --------------------------------------------------------------------------- #
def test_chat_logprobs_and_top_logprobs_are_refused(client):
    for stream in (False, True):
        assert_refusal(
            post_chat(client, logprobs=True, stream=stream),
            CHAT_LOGPROBS_MSG,
            f"chat logprobs=true stream={stream}",
        )
        assert_refusal(
            post_chat(client, top_logprobs=2, stream=stream),
            TOP_LOGPROBS_MSG,
            f"chat top_logprobs=2 stream={stream}",
        )


# --------------------------------------------------------------------------- #
# T4 -- the refusal is a handler-level pre-flight, not an engine failure.
# --------------------------------------------------------------------------- #
class CountingEngine:
    """Delegates to a real engine but records every generate() entry."""

    def __init__(self, inner):
        self._inner = inner
        self.generate_calls = 0

    def __getattr__(self, name):
        return getattr(self._inner, name)

    async def generate(self, *args, **kwargs):
        self.generate_calls += 1
        async for item in self._inner.generate(*args, **kwargs):
            yield item


def test_refusal_happens_before_the_engine(tiny_model):
    engine = CountingEngine(make_engine(tiny_model))
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as counting_client:
        for stream in (False, True):
            response = post_completion(counting_client, logprobs=5, stream=stream)
            assert_refusal(response, LOGPROBS_MSG, f"pre-flight stream={stream}")
        assert engine.generate_calls == 0

        # ... while a healthy sibling on the same engine does reach generate(),
        # so the counter is a live measurement and not a fixture artefact.
        assert post_completion(counting_client, max_tokens=2).status_code == 200
        assert engine.generate_calls == 1


# --------------------------------------------------------------------------- #
# T5 -- falsy spellings stay accepted, and the response keeps its null.
# --------------------------------------------------------------------------- #
def test_falsy_spellings_stay_accepted(client):
    assert post_completion(client, logprobs=None).status_code == 200
    assert post_completion(client, echo=False).status_code == 200

    response = post_completion(client, logprobs=None, echo=False)
    assert response.status_code == 200
    choice = response.json()["choices"][0]
    # null is the correct OpenAI value when nothing was asked, so the hardcoded
    # response field must not change.
    assert choice["logprobs"] is None

    assert post_chat(client, logprobs=False).status_code == 200
    assert post_chat(client, logprobs=None).status_code == 200
    assert post_chat(client, top_logprobs=None).status_code == 200


# --------------------------------------------------------------------------- #
# T6 -- unrelated unknown fields keep the lenient treatment they are pinned to.
# --------------------------------------------------------------------------- #
def test_unrelated_unknown_fields_stay_lenient(client):
    assert post_completion(client, presence_penalty=0.5, logit_bias={}).status_code == 200
    assert post_chat(client, presence_penalty=0.5, logit_bias={}).status_code == 200


# --------------------------------------------------------------------------- #
# T7 -- the per-door ``0`` asymmetry is deliberate: 0 logprobs on completions
#       is a request for the chosen token's logprob, 0 on chat is "off".
# --------------------------------------------------------------------------- #
def test_completion_zero_is_a_request_but_chat_zero_is_not(client):
    assert_refusal(post_completion(client, logprobs=0), LOGPROBS_MSG, "completions logprobs=0")
    assert post_chat(client, logprobs=0).status_code == 200


# --------------------------------------------------------------------------- #
# T8 -- one envelope with the pre-existing pre-flight refusals.
# --------------------------------------------------------------------------- #
def test_refusal_shape_matches_the_zero_token_refusal(client):
    zero_token = client.post("/v1/completions", json={"prompt": "", "max_tokens": 2})
    assert zero_token.status_code == 400
    assert zero_token.content == error_bytes("prompt must contain at least one token")

    ours = post_completion(client, logprobs=5)
    assert ours.status_code == zero_token.status_code
    assert ours.headers["content-type"] == zero_token.headers["content-type"]
    ours_body = json.loads(ours.content)
    assert set(ours_body) == set(json.loads(zero_token.content))
    assert set(ours_body["error"]) == set(json.loads(zero_token.content)["error"])

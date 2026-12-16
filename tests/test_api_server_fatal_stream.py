"""A fatal engine must never be reported as a successful stream.

A dead step thread used to answer ``stream=true`` with HTTP 200 and a trailing
``data: [DONE]`` -- the same bytes a successful request ends with -- while
``/health`` said 503 and the identical ``stream=false`` payload said 500. A
client could not tell "the engine is gone" from "the model produced nothing".

The contract this file pins:

* a request that received 200 either ends in ``[DONE]`` or ends in an
  ``engine_error`` frame with NO ``[DONE]``;
* a request that cannot be served at all gets a 500 ``server_error`` before the
  first body byte, byte-identical to the non-streaming refusal;
* a *per-request* failure on a live engine (140620's rejected prompt) keeps its
  old shape: error frame for the failed candidate, siblings still streamed,
  terminal ``[DONE]``. Only fatality is terminal.

``_stream_completions`` / ``_stream_chat`` are driven here through
``engine.generate`` stubs, so every assertion is about the SSE boundary and
needs no model compute. ``T6``/``T7`` are byte-identity pins: their expected
text was captured on the unedited base commit c9a2d9b and they pass there
unchanged, which is what makes them a proof of "no bytes moved" rather than a
proof of self-consistency.
"""

import json
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from mini_vllm.server.api_server import create_app
from tests.test_api_server import make_engine

DEAD = "step loop exploded"

COMPLETION_PAYLOAD = {"prompt": "w3 w4", "max_tokens": 4, "temperature": 0}
CHAT_PAYLOAD = {"messages": [{"role": "user", "content": "w3 w4 w5"}], "max_tokens": 3, "temperature": 0}

#: Exact bytes of a healthy ``/v1/completions`` stream, captured on c9a2d9b
#: with the request id and ``created`` normalised. Nothing here may change.
COMPLETIONS_HEALTHY_SSE = (
    'data: {"id": "<id>", "object": "text_completion", "created": <created>, "model": "tiny", '
    '"choices": [{"text": "w15", "index": 0, "logprobs": null, "finish_reason": null}]}\n\n'
    'data: {"id": "<id>", "object": "text_completion", "created": <created>, "model": "tiny", '
    '"choices": [{"text": " w50", "index": 0, "logprobs": null, "finish_reason": null}]}\n\n'
    'data: {"id": "<id>", "object": "text_completion", "created": <created>, "model": "tiny", '
    '"choices": [{"text": " w21", "index": 0, "logprobs": null, "finish_reason": null}]}\n\n'
    'data: {"id": "<id>", "object": "text_completion", "created": <created>, "model": "tiny", '
    '"choices": [{"text": " w15", "index": 0, "logprobs": null, "finish_reason": "length"}]}\n\n'
    "data: [DONE]\n\n"
)

#: Same, for ``/v1/chat/completions``: role chunk first, then content, then the
#: empty-delta finish chunk. Captured on c9a2d9b.
CHAT_HEALTHY_SSE = (
    'data: {"id": "<id>", "object": "chat.completion.chunk", "created": <created>, "model": "tiny", '
    '"choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": null}]}\n\n'
    'data: {"id": "<id>", "object": "chat.completion.chunk", "created": <created>, "model": "tiny", '
    '"choices": [{"index": 0, "delta": {"content": "w65"}, "finish_reason": null}]}\n\n'
    'data: {"id": "<id>", "object": "chat.completion.chunk", "created": <created>, "model": "tiny", '
    '"choices": [{"index": 0, "delta": {"content": " w65"}, "finish_reason": null}]}\n\n'
    'data: {"id": "<id>", "object": "chat.completion.chunk", "created": <created>, "model": "tiny", '
    '"choices": [{"index": 0, "delta": {}, "finish_reason": "length"}]}\n\n'
    "data: [DONE]\n\n"
)

COMPLETIONS_HEALTHY_BODY = {
    "prompt": "w3 w4 w5 w6 w7 w8 w9 w10 w11 w12",
    "max_tokens": 4,
    "temperature": 0,
    "stream": True,
}
CHAT_HEALTHY_BODY = {
    "messages": [{"role": "user", "content": "w3 w4 w5"}],
    "max_tokens": 3,
    "temperature": 0,
    "stream": True,
}


# --------------------------------------------------------------------------- #
# Fixtures and helpers
# --------------------------------------------------------------------------- #


@pytest.fixture()
def engine(tiny_model):
    """A fresh engine per test: these tests mutate ``_fatal``."""
    return make_engine(tiny_model)


@pytest.fixture()
def client(engine):
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    # raise_server_exceptions=False is what a real HTTP client sees: the guard
    # raises, the app's Exception handler turns that into the 500 response.
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def live_client(tiny_model):
    """A real engine, for the two byte-identity pins."""
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as test_client:
        yield test_client


def _kill(engine):
    """The state the step-thread crash handler records (api_server.py:249)."""
    engine._fatal = RuntimeError(DEAD)


def _chunk(text="", finished=False, finish_reason=None, usage=None):
    """The subset of ``RequestOutput`` the streaming consumers read."""
    return SimpleNamespace(
        outputs=[SimpleNamespace(delta=text, finish_reason=finish_reason)],
        finished=finished,
        usage=usage,
    )


def _usage(prompt_tokens=3, completion_tokens=2):
    return SimpleNamespace(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
    )


def _events(text):
    events = []
    for line in text.splitlines():
        if not line.startswith("data: "):
            continue
        payload = line[len("data: ") :]
        events.append("[DONE]" if payload == "[DONE]" else json.loads(payload))
    return events


def _normalise(raw):
    """Blank the two per-request fields; every other byte is compared."""
    normalised = re.sub(r'"id": "[^"]*"', '"id": "<id>"', raw)
    return re.sub(r'"created": \d+', '"created": <created>', normalised)


def _stream_text(client, path, payload):
    with client.stream("POST", path, json=payload) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        return response.read().decode()


# --------------------------------------------------------------------------- #
# Fatal at entry: a real 500, before any body byte
# --------------------------------------------------------------------------- #


def test_completions_stream_on_a_dead_engine_is_a_500(engine, client):
    _kill(engine)

    refusal = client.post("/v1/completions", json={**COMPLETION_PAYLOAD, "stream": True})

    assert refusal.status_code == 500
    assert refusal.headers["content-type"].startswith("application/json")
    body = refusal.json()
    assert set(body) == {"error"}
    assert body["error"]["type"] == "server_error"
    assert body["error"]["message"]
    # The internal cause stays in the server log, not in the response.
    assert DEAD not in refusal.text
    # Not a stream that opens and closes: no SSE frame at all, no terminator.
    assert b"data:" not in refusal.content
    assert b"[DONE]" not in refusal.content

    non_stream = client.post("/v1/completions", json=COMPLETION_PAYLOAD)
    assert non_stream.status_code == 500
    # One handler, one body: the stream and non-stream refusals are identical.
    assert refusal.content == non_stream.content
    assert refusal.headers["content-type"] == non_stream.headers["content-type"]

    # /health keeps its own vocabulary for the same state.
    health = client.get("/health")
    assert health.status_code == 503
    assert health.json()["status"] == "error"


def test_chat_stream_on_a_dead_engine_is_a_500(engine, client):
    _kill(engine)

    refusal = client.post("/v1/chat/completions", json={**CHAT_PAYLOAD, "stream": True})

    assert refusal.status_code == 500
    assert refusal.json()["error"]["type"] == "server_error"
    assert b"data:" not in refusal.content
    assert b"[DONE]" not in refusal.content
    # The role chunk used to be yielded before the engine was ever consulted;
    # a refusal must precede it, i.e. precede every body byte.
    assert b"chat.completion.chunk" not in refusal.content

    non_stream = client.post("/v1/chat/completions", json=CHAT_PAYLOAD)
    assert non_stream.status_code == 500
    assert refusal.content == non_stream.content


# --------------------------------------------------------------------------- #
# Fatal mid-stream: one error frame, no usage chunk, no terminator
# --------------------------------------------------------------------------- #


def test_fatal_mid_stream_drops_the_usage_chunk_and_done(engine, client, monkeypatch):
    async def stream(*args, **kwargs):
        yield _chunk("w1")
        yield _chunk("", finished=True, finish_reason="length", usage=_usage())
        _kill(engine)
        raise RuntimeError(DEAD)
        yield  # pragma: no cover - unreachable, makes this an async generator

    monkeypatch.setattr(engine, "generate", stream)
    payload = {**COMPLETION_PAYLOAD, "stream": True, "stream_options": {"include_usage": True}}

    # Headers are committed at the first byte, so 200 is the ceiling here; what
    # changes is the tail, which must stop at the error frame.
    events = _events(_stream_text(client, "/v1/completions", payload))

    assert len(events) == 3
    assert events[0]["choices"][0]["text"] == "w1"
    assert events[1]["choices"][0]["finish_reason"] == "length"
    assert events[2]["error"]["type"] == "engine_error"
    assert "[DONE]" not in events
    # The finished choice's usage would have been emitted today; a dead engine
    # must not bill a request it could not serve.
    # The stream may carry `usage: null` on its token chunks (OpenAI shape);
    # what a dead engine must never do is emit an actual usage *object*.
    assert not any(isinstance(event, dict) and event.get("usage") is not None for event in events)


def test_chat_fatal_mid_stream_drops_the_done(engine, client, monkeypatch):
    async def stream(*args, **kwargs):
        yield _chunk("w1")
        yield _chunk("", finished=True, finish_reason="length", usage=_usage())
        _kill(engine)
        raise RuntimeError(DEAD)
        yield  # pragma: no cover

    monkeypatch.setattr(engine, "generate", stream)
    payload = {**CHAT_PAYLOAD, "stream": True, "stream_options": {"include_usage": True}}

    events = _events(_stream_text(client, "/v1/chat/completions", payload))

    assert events[0]["choices"][0]["delta"] == {"role": "assistant", "content": ""}
    assert events[1]["choices"][0]["delta"] == {"content": "w1"}
    assert events[2]["choices"][0]["finish_reason"] == "length"
    assert events[3]["error"]["type"] == "engine_error"
    assert len(events) == 4
    assert "[DONE]" not in events
    # The stream may carry `usage: null` on its token chunks (OpenAI shape);
    # what a dead engine must never do is emit an actual usage *object*.
    assert not any(isinstance(event, dict) and event.get("usage") is not None for event in events)


# --------------------------------------------------------------------------- #
# The other error path must NOT move: a per-request failure on a live engine
# --------------------------------------------------------------------------- #


def test_nonfatal_rejected_candidate_keeps_its_siblings_and_done(engine, client, monkeypatch):
    """140620's rejected prompt is a ValueError on a live engine, not a fatal.

    The consumer guard is keyed on ``engine.is_fatal()`` for exactly this
    reason: an unconditional ``return`` after the error frame would truncate
    the surviving candidates of a partially rejected ``n>1`` batch.
    """

    async def stream(prompt, params, request_id):
        if request_id.endswith("-1"):  # candidate 1 is rejected by admission
            raise ValueError("prompt rejected by admission")
        yield _chunk("w1")
        yield _chunk("", finished=True, finish_reason="stop", usage=_usage())

    monkeypatch.setattr(engine, "generate", stream)
    payload = {
        "prompt": "w3 w4",
        "max_tokens": 2,
        "temperature": 0,
        "n": 2,
        "stream": True,
        "stream_options": {"include_usage": True},
    }

    assert engine.is_fatal() is False
    events = _events(_stream_text(client, "/v1/completions", payload))

    # The rejected candidate is reported as an error frame...
    errors = [event for event in events if isinstance(event, dict) and "error" in event]
    assert len(errors) == 1
    assert errors[0]["error"]["type"] == "engine_error"
    assert "rejected by admission" in errors[0]["error"]["message"]
    # ...its healthy sibling still delivers every chunk...
    choice_0 = [event["choices"][0] for event in events if isinstance(event, dict) and event.get("choices")]
    assert [chunk["text"] for chunk in choice_0] == ["w1", ""]
    assert choice_0[-1]["finish_reason"] == "stop"
    # ...the request is still billed exactly once...
    usage = [event for event in events if isinstance(event, dict) and event.get("usage") is not None]
    assert len(usage) == 1
    assert usage[0]["usage"] == {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5}
    # ...and only then is the stream terminated normally.
    assert events[-1] == "[DONE]"


# --------------------------------------------------------------------------- #
# Healthy path: byte-identical
# --------------------------------------------------------------------------- #


def test_completions_healthy_stream_bytes_are_unchanged(live_client):
    raw = _stream_text(live_client, "/v1/completions", COMPLETIONS_HEALTHY_BODY)

    # Exactly one request id and one timestamp per stream: if that ever stops
    # being true, normalising them would hide a real difference.
    assert len(set(re.findall(r'"id": "([^"]*)"', raw))) == 1
    assert len(set(re.findall(r'"created": (\d+)', raw))) == 1
    assert raw.endswith("data: [DONE]\n\n")
    assert "engine_error" not in raw
    assert _normalise(raw) == COMPLETIONS_HEALTHY_SSE


def test_chat_healthy_stream_bytes_are_unchanged(live_client):
    raw = _stream_text(live_client, "/v1/chat/completions", CHAT_HEALTHY_BODY)

    assert len(set(re.findall(r'"id": "([^"]*)"', raw))) == 1
    assert len(set(re.findall(r'"created": (\d+)', raw))) == 1
    assert raw.endswith("data: [DONE]\n\n")
    assert "engine_error" not in raw
    assert _normalise(raw) == CHAT_HEALTHY_SSE

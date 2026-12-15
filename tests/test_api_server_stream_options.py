"""``stream_options.include_usage`` is a boolean request field, not a truthiness test.

On the base tree both request models type ``stream_options`` as
``dict[str, Any] | None`` (protocol.py:28, :72) and both doors read it with
``bool((body.stream_options or {}).get("include_usage"))``
(api_server.py:546, :700).  A JSON string is truthy, so a client that sent
``{"include_usage": "false"}`` -- the shape a weakly typed client library emits
-- was answered with the *opposite* of what it asked for: a terminal
``usage`` chunk it did not request.  Anything truthy did the same
(``"0"``, ``"no"``, ``1.5``, ``[1]``), and the only shape the schema rejected
was ``stream_options`` itself being a non-object (``5`` -> 400).

The contract this file pins, on both shipped streaming doors:

* every documented way of saying "do not send usage" sends no usage chunk
  (``false``, an omitted or ``null`` field, ``{}``, and the strings ``"false"``,
  ``"0"``, ``"no"`` that a coercion-unaware client produces);
* every documented way of saying "send usage" sends exactly one usage chunk
  with a non-zero total (``true`` and the string ``"true"``);
* a value that is not a boolean at all is refused with the app's existing
  400 ``invalid_request_error`` envelope instead of being silently coerced to
  true -- the same treatment ``stream_options: 5`` already received;
* the content frames are untouched by any of it: the same request with a
  falsey and with a truthy ``include_usage`` emits the same text and the same
  finish reason, so the only difference is the usage chunk itself.
"""

import json

import pytest
from fastapi.testclient import TestClient

from mini_vllm.server.api_server import create_app
from tests.test_api_server import make_engine

pytestmark = pytest.mark.usefixtures("tiny_model")

COMPLETIONS = "/v1/completions"
CHAT = "/v1/chat/completions"

COMPLETION_PAYLOAD = {"prompt": "w3 w4", "max_tokens": 2, "temperature": 0, "stream": True}
CHAT_PAYLOAD = {
    "messages": [{"role": "user", "content": "w3 w4 w5"}],
    "max_tokens": 2,
    "temperature": 0,
    "stream": True,
}

#: ``(path, payload)`` for both streaming doors; ``id`` keeps pytest readable.
DOORS = [
    pytest.param(COMPLETIONS, COMPLETION_PAYLOAD, id="completions"),
    pytest.param(CHAT, CHAT_PAYLOAD, id="chat"),
]

#: ``with_options`` sentinel: the request carries no ``stream_options`` key at all.
OMITTED = object()

#: Every documented spelling of "no usage chunk", including the string forms.
NO_USAGE = [
    pytest.param(OMITTED, id="omitted"),
    pytest.param(None, id="null"),
    pytest.param({}, id="empty-object"),
    pytest.param({"include_usage": False}, id="false"),
    pytest.param({"include_usage": "false"}, id="string-false"),
    pytest.param({"include_usage": "0"}, id="string-zero"),
    pytest.param({"include_usage": "no"}, id="string-no"),
    pytest.param({"include_usage": 0}, id="int-zero"),
]

#: Every documented spelling of "send one usage chunk".
USAGE = [
    pytest.param({"include_usage": True}, id="true"),
    pytest.param({"include_usage": "true"}, id="string-true"),
    pytest.param({"include_usage": 1}, id="int-one"),
]

#: Values that are not booleans.  Coercing these to ``True`` is how the bug
#: was reachable; refusing them matches ``stream_options: 5``.
NOT_A_BOOLEAN = [
    pytest.param(1.5, id="float"),
    pytest.param([1], id="list"),
    pytest.param("maybe", id="garbage-string"),
    pytest.param({"include_usage": "maybe"}, id="garbage-string-field"),
    pytest.param({"include_usage": [1]}, id="list-field"),
    pytest.param({"include_usage": 1.5}, id="float-field"),
]


@pytest.fixture(scope="module")
def client(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as test_client:
        yield test_client


def sse_events(response):
    """Decode an SSE body into its JSON frames plus the trailing ``[DONE]``."""
    events = []
    for line in response.iter_lines():
        if not line or not line.startswith("data: "):
            continue
        payload = line[len("data: ") :]
        events.append("[DONE]" if payload == "[DONE]" else json.loads(payload))
    return events


def stream(client, path, body):
    with client.stream("POST", path, json=body) as response:
        assert response.status_code == 200, response.read()
        assert response.headers["content-type"].startswith("text/event-stream")
        return sse_events(response)


def with_options(payload, options):
    body = dict(payload)
    if options is not OMITTED:
        body["stream_options"] = options
    return body


def content_frames(events):
    """The choice-bearing frames, with the usage-only frame removed."""
    return [e for e in events if e != "[DONE]" and not e.get("usage")]


@pytest.mark.parametrize("options", NO_USAGE)
@pytest.mark.parametrize("path,payload", DOORS)
def test_no_usage_chunk_unless_it_is_asked_for(client, path, payload, options):
    events = stream(client, path, with_options(payload, options))

    assert events[-1] == "[DONE]"
    assert [e for e in events if e != "[DONE]" and e.get("usage")] == []
    # A usage-only frame is also the only frame allowed to carry empty choices,
    # so the falsey spellings must fill the stream with content frames alone.
    assert all(e["choices"] for e in events if e != "[DONE]")


@pytest.mark.parametrize("options", USAGE)
@pytest.mark.parametrize("path,payload", DOORS)
def test_exactly_one_usage_chunk_when_it_is_asked_for(client, path, payload, options):
    events = stream(client, path, with_options(payload, options))

    assert events[-1] == "[DONE]"
    usage_chunks = [e for e in events if e != "[DONE]" and e.get("usage")]
    assert len(usage_chunks) == 1
    assert usage_chunks[0]["usage"]["total_tokens"] > 0
    assert usage_chunks[0]["usage"]["completion_tokens"] > 0


@pytest.mark.parametrize("options", NOT_A_BOOLEAN)
@pytest.mark.parametrize("path,payload", DOORS)
def test_a_non_boolean_stream_options_is_refused(client, path, payload, options):
    response = client.post(path, json=with_options(payload, options))

    assert response.status_code == 400
    body = response.json()
    assert body["error"]["type"] == "invalid_request_error"
    # The refusal names the offending field, like every other 400 in this app.
    assert "stream_options" in body["error"]["message"]


def streamed_text(frames, path):
    """The assistant text a client would concatenate out of the content frames."""
    if path == COMPLETIONS:
        return "".join(frame["choices"][0]["text"] for frame in frames)
    return "".join(frame["choices"][0]["delta"].get("content") or "" for frame in frames)


@pytest.mark.parametrize("path,payload", DOORS)
def test_the_usage_flag_moves_no_content_bytes(client, path, payload):
    off = content_frames(stream(client, path, with_options(payload, {"include_usage": False})))
    on = content_frames(stream(client, path, with_options(payload, {"include_usage": True})))

    assert len(off) == len(on)
    assert [c["choices"][0]["finish_reason"] for c in off] == [
        c["choices"][0]["finish_reason"] for c in on
    ]
    assert streamed_text(off, path) == streamed_text(on, path)
    assert streamed_text(off, path) != ""

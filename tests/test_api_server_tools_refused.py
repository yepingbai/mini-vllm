"""The OpenAI tool-calling contract must be refused, not silently swallowed.

``ChatCompletionRequest`` is ``extra="allow"`` so that real clients can send
parameters this server does not implement without a 422.  The whole
tool-calling family fell into that hole: ``tools``, ``tool_choice``,
``parallel_tool_calls``, the legacy ``functions``/``function_call`` pair and the
message-level ``tool_calls``/``tool_call_id`` were never declared, so they were
accepted as unknown extras, dropped, and the request was answered 200 with an
ordinary prose completion that is character-identical to the same request sent
without tools.

That is not a quality knob like ``best_of``.  ``tool_choice="required"`` is a
hard constraint: the caller asked for a structured ``message.tool_calls`` and
receives prose with no ``tool_calls`` key, so nothing in the response says the
constraint was dropped.  Multi-turn history is worse than merely omitted:
``ChatMessage.text`` flattens an assistant turn that carried ``tool_calls`` to
``""``, so the ``<tool_call>...</tool_call>`` block disappears while the
following ``<tool_response>`` remains -- a dangling tool response after an
empty assistant turn.  The rendered prompt is not a superset either: Qwen3's
chat template does have a live ``{%- if tools %}`` branch, but the server never
passes ``tools`` to it (79 characters rendered instead of 691 on the real
checkpoint; neither ``# Tools`` nor the function name appears).

So this gets the same answer as ``echo`` and ``suffix``: declare the fields and
refuse a request that actually asks for tools with a typed
``400 invalid_request_error``.  No-op attachments -- ``tools: []``,
``tools: null``, ``tool_choice: "none"``/``null``/``"auto"`` -- keep today's
byte-identical 200, and ``extra="allow"`` stays untouched for every unrelated
parameter.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm.server.api_server import create_app
from tests.test_api_server import make_engine

pytestmark = pytest.mark.usefixtures("tiny_model")

_MESSAGES = [{"role": "user", "content": "w3 w4 w5 w6"}]
_TOOL = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "current weather",
        "parameters": {"type": "object", "properties": {"city": {"type": "string"}}},
    },
}


@pytest.fixture(scope="module")
def client(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=4)
    with TestClient(app) as test_client:
        yield test_client


def _chat(client, **extra):
    payload = {"messages": _MESSAGES, "max_tokens": 2, "temperature": 0.0, **extra}
    return client.post("/v1/chat/completions", json=payload)


def _body_without_volatile(response):
    return {k: v for k, v in response.json().items() if k not in ("id", "created", "model")}


def test_tools_are_refused_with_typed_400(client):
    """RED before the fix: this was a 200 whose message had no ``tool_calls``."""
    response = _chat(client, tools=[_TOOL])

    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["type"] == "invalid_request_error"
    assert "tool" in error["message"].lower()


@pytest.mark.parametrize(
    "extra",
    [
        {"tool_choice": "required"},
        {"tool_choice": {"type": "function", "function": {"name": "get_weather"}}},
        {"parallel_tool_calls": True},
        {"functions": [{"name": "get_weather"}]},
        {"function_call": {"name": "get_weather"}},
    ],
)
def test_every_tool_calling_field_is_refused(client, extra):
    response = _chat(client, **extra)

    assert response.status_code == 400, response.text
    assert response.json()["error"]["type"] == "invalid_request_error"


@pytest.mark.parametrize(
    "messages",
    [
        [{"role": "assistant", "content": None, "tool_calls": [{"id": "call_1"}]},
         {"role": "tool", "tool_call_id": "call_1", "content": "18C"}],
        [{"role": "tool", "content": "18C", "tool_call_id": "call_1"}],
    ],
)
def test_message_level_tool_state_is_refused(client, messages):
    """A flattened tool turn leaves a dangling ``<tool_response>`` in the prompt."""
    payload = {"messages": messages, "max_tokens": 2, "temperature": 0.0}
    response = client.post("/v1/chat/completions", json=payload)

    assert response.status_code == 400, response.text
    assert response.json()["error"]["type"] == "invalid_request_error"


def test_streamed_tool_request_is_refused_before_the_status_line(client):
    payload = {"messages": _MESSAGES, "max_tokens": 2, "temperature": 0.0,
               "tools": [_TOOL], "stream": True}
    with client.stream("POST", "/v1/chat/completions", json=payload) as response:
        assert response.status_code == 400, response.read()
        assert response.headers.get("content-type", "").startswith("application/json")
        body = response.read()

    assert b"data:" not in body
    assert b"[DONE]" not in body


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {"tools": []},
        {"tools": None},
        {"tool_choice": "none"},
        {"tool_choice": None},
        {"tool_choice": "auto"},
        {"parallel_tool_calls": False},
        {"function_call": "auto"},
        {"function_call": None},
        {"presence_penalty": 0.5, "logit_bias": {}},
    ],
)
def test_no_op_tool_shapes_keep_the_byte_identical_200(client, extra):
    """Only a request that actually asks for tools is refused."""
    baseline = _chat(client)
    assert baseline.status_code == 200, baseline.text

    response = _chat(client, **extra)

    assert response.status_code == 200, response.text
    assert _body_without_volatile(response) == _body_without_volatile(baseline)


def test_plain_chat_is_unchanged(client):
    response = _chat(client)

    assert response.status_code == 200, response.text
    message = response.json()["choices"][0]["message"]
    assert set(message) == {"role", "content"}
    assert "tool_calls" not in message

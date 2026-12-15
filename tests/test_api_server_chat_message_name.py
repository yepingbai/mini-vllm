"""``ChatMessage.name`` has to reach the chat template.

``ChatMessage`` declares ``name`` (``mini_vllm/server/protocol.py:36``), so a
request may carry it, and the ``_LENIENT`` model accepts it without complaint.
The single place a message is projected into the template
(``mini_vllm/server/api_server.py:185``) used to copy only ``role`` and the
flattened content, so the field was accepted, validated, and then dropped: the
answer was byte-identical to the answer for the same request without a name, on
both chat transports, and the no-template transcript dropped it too.

The repo settled the general question in cycle 143001 (``min_tokens``): a field
the schema declares and the engine honours is a defect when the HTTP layer
discards it.  ``name`` is the same shape -- declared, documented by OpenAI as
participant information the model should see, and never read anywhere in
``mini_vllm/`` before this module.

The pins below are deliberately two-sided.  They require the name to reach the
template, and they require a nameless message to keep *exactly* today's dict, so
a template that tests ``'name' in message`` cannot start behaving differently
for every existing client.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm import AsyncLLMEngine
from mini_vllm.server.api_server import _apply_chat_template, create_app
from mini_vllm.server.protocol import ChatMessage


class TemplateRecorder:
    """A tokenizer stand-in that records the message dicts it is handed."""

    def __init__(self, *, template="{% for m in messages %}{{ m.role }}: {{ m.content }}\n{% endfor %}", raises=None):
        self.chat_template = template
        self.calls = []
        self._raises = raises

    def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True, **kwargs):
        self.calls.append([dict(message) for message in messages])
        if self._raises is not None:
            raise self._raises
        return "".join(
            "%s%s: %s\n" % (m["role"], " (%s)" % m["name"] if "name" in m else "", m["content"])
            for m in messages
        )

    def encode(self, text, add_special_tokens=True):
        return [ord(character) for character in text]


def rendered_recorder(*messages):
    recorder = TemplateRecorder()
    _apply_chat_template(recorder, list(messages))
    return recorder


# --------------------------------------------------------------- one door, once


def test_the_template_receives_the_message_name():
    recorder = rendered_recorder(ChatMessage(role="user", content="w3 w4", name="alice"))
    assert recorder.calls == [[{"role": "user", "content": "w3 w4", "name": "alice"}]]


def test_a_nameless_message_does_not_gain_a_name_key():
    recorder = rendered_recorder(ChatMessage(role="user", content="w3 w4"))
    assert recorder.calls == [[{"role": "user", "content": "w3 w4"}]]
    assert "name" not in recorder.calls[0][0]


def test_a_template_that_renders_the_name_produces_a_different_prompt():
    named = _apply_chat_template(
        TemplateRecorder(), [ChatMessage(role="user", content="w3 w4", name="alice")]
    )
    nameless = _apply_chat_template(
        TemplateRecorder(), [ChatMessage(role="user", content="w3 w4")]
    )
    assert "alice" in named
    assert "alice" not in nameless
    assert named != nameless


def test_only_the_messages_that_name_themselves_gain_the_key():
    recorder = rendered_recorder(
        ChatMessage(role="system", content="be brief"),
        ChatMessage(role="user", content="w3 w4", name="alice"),
        ChatMessage(role="assistant", content="ok"),
    )
    assert recorder.calls == [
        [
            {"role": "system", "content": "be brief"},
            {"role": "user", "content": "w3 w4", "name": "alice"},
            {"role": "assistant", "content": "ok"},
        ]
    ]


def test_the_no_template_fallback_transcript_includes_the_name():
    recorder = TemplateRecorder(template=None, raises=ValueError("no chat template"))
    transcript = _apply_chat_template(
        recorder, [ChatMessage(role="user", content="w3 w4", name="alice")]
    )
    assert "alice" in transcript
    assert transcript.endswith("assistant: ")


def test_the_no_template_fallback_leaves_a_nameless_transcript_unchanged():
    recorder = TemplateRecorder(template=None, raises=ValueError("no chat template"))
    transcript = _apply_chat_template(recorder, [ChatMessage(role="user", content="w3 w4")])
    assert transcript == "user: w3 w4\nassistant: "


def test_an_empty_name_is_still_the_client_s_request():
    recorder = rendered_recorder(ChatMessage(role="user", content="w3 w4", name=""))
    assert recorder.calls[0][0]["name"] == ""


def test_the_template_kwargs_retry_keeps_the_name():
    class RejectingRecorder(TemplateRecorder):
        def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True, **kwargs):
            self.calls.append([dict(message) for message in messages])
            if kwargs:
                raise TypeError("apply_chat_template() got an unexpected keyword argument")
            return "ok"

    recorder = RejectingRecorder()
    text = _apply_chat_template(
        recorder,
        [ChatMessage(role="user", content="w3 w4", name="alice")],
        {"enable_thinking": False},
    )
    assert text == "ok"
    assert [call[0].get("name") for call in recorder.calls] == ["alice", "alice"]


# ------------------------------------------------------------- both doors, once


@pytest.fixture(scope="module")
def namer(tiny_model):
    """A tiny engine whose tokenizer records the dicts the template receives."""

    engine = AsyncLLMEngine(
        tiny_model,
        device="cpu",
        dtype="float32",
        max_model_len=128,
        max_num_seqs=4,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )
    tokenizer = TemplateRecorder()
    app = create_app(engine, tokenizer, served_model_name="tiny", default_max_tokens=2)
    with TestClient(app) as test_client:
        yield test_client, tokenizer


@pytest.mark.parametrize("stream", [False, True], ids=["json", "sse"])
def test_the_chat_door_hands_the_name_to_the_template(namer, stream):
    test_client, tokenizer = namer
    tokenizer.calls.clear()
    response = test_client.post(
        "/v1/chat/completions",
        json={
            "messages": [{"role": "user", "content": "w3 w4", "name": "alice"}],
            "max_tokens": 2,
            "temperature": 0,
            "stream": stream,
        },
    )
    assert response.status_code == 200
    assert tokenizer.calls, "the template was never called"
    assert tokenizer.calls[0] == [{"role": "user", "content": "w3 w4", "name": "alice"}]


@pytest.mark.parametrize("stream", [False, True], ids=["json", "sse"])
def test_the_chat_door_keeps_a_nameless_request_nameless(namer, stream):
    test_client, tokenizer = namer
    tokenizer.calls.clear()
    response = test_client.post(
        "/v1/chat/completions",
        json={
            "messages": [{"role": "user", "content": "w3 w4"}],
            "max_tokens": 2,
            "temperature": 0,
            "stream": stream,
        },
    )
    assert response.status_code == 200
    assert tokenizer.calls[0] == [{"role": "user", "content": "w3 w4"}]

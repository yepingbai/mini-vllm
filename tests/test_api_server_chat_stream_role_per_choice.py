"""Streaming chat must open every choice, not only choice 0.

The OpenAI chat stream starts each choice with exactly one ``{"role": "assistant",
"content": ""}`` delta carrying that choice's index; the client keys its per-choice
accumulators off that frame.  ``_stream_chat`` emitted the preamble once, with the
index hard-coded to 0, so a request with ``n > 1`` never announced choices 1..n-1 --
their content frames then arrived for indices that had no role frame at all, while
the non-streaming branch of the same endpoint sets ``message.role`` on every choice.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm.server.api_server import create_app
from tests.test_api_server import make_engine, sse_events

pytestmark = pytest.mark.usefixtures("tiny_model")

PROMPT = {"messages": [{"role": "user", "content": "w3 w4 w5"}]}


@pytest.fixture(scope="module")
def client(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as test_client:
        yield test_client


def stream_chat(client, **body):
    payload = dict(PROMPT)
    payload.update(body)
    payload["stream"] = True
    with client.stream("POST", "/v1/chat/completions", json=payload) as response:
        assert response.status_code == 200
        return sse_events(response)


def choice_frames(events):
    """The event stream minus ``[DONE]``, keeping only frames that carry a choice."""
    return [event for event in events[:-1] if event.get("choices")]


def role_indices(frames):
    return sorted({f["choices"][0]["index"] for f in frames if "role" in f["choices"][0]["delta"]})


def content_indices(frames):
    return sorted(
        {
            f["choices"][0]["index"]
            for f in frames
            if f["choices"][0]["delta"].get("content") or f["choices"][0]["finish_reason"]
        }
    )


def test_every_streamed_choice_gets_a_role_frame(client):
    events = stream_chat(client, n=3, max_tokens=2, temperature=0)
    assert events[-1] == "[DONE]"
    frames = choice_frames(events)

    # Every choice that streams content or a finish reason must also be announced.
    assert content_indices(frames) == [0, 1, 2]
    assert role_indices(frames) == [0, 1, 2]


def test_role_frame_precedes_each_choices_content(client):
    frames = choice_frames(stream_chat(client, n=3, max_tokens=2, temperature=0))
    first_frame_index = {}
    for position, frame in enumerate(frames):
        first_frame_index.setdefault(frame["choices"][0]["index"], position)
    role_position = {
        frame["choices"][0]["index"]: position
        for position, frame in enumerate(frames)
        if "role" in frame["choices"][0]["delta"]
    }
    for index in (0, 1, 2):
        assert role_position[index] == first_frame_index[index], f"choice {index} is opened late"


def test_single_choice_stream_keeps_its_exact_first_frame(client):
    events = stream_chat(client, n=1, max_tokens=3, temperature=0)
    frames = choice_frames(events)
    assert frames[0]["choices"][0] == {
        "index": 0,
        "delta": {"role": "assistant", "content": ""},
        "finish_reason": None,
    }
    # And the preamble still appears exactly once for n == 1.
    assert len([f for f in frames if "role" in f["choices"][0]["delta"]]) == 1

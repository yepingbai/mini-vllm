"""`include_usage` streams must carry ``"usage": null`` on every non-final chunk.

OpenAI's documented shape for ``stream_options: {"include_usage": true}`` is a
*single* trailing chunk with ``choices == []`` holding the whole-request usage,
and, quoting the API reference, "all other chunks will also include a usage
field, but with a null value".  This server emitted the trailing chunk but
simply left the key out everywhere else, so a client that walks the stream with
``chunk["usage"]`` (rather than ``chunk.get("usage")``) raises ``KeyError`` on
the first token of every streamed response.

The sibling test ``test_chat_stream_usage_matches_non_stream_and_has_no_choice``
claimed in its docstring to check "OpenAI's shape" while asserting the opposite
(``"usage" not in c``); it is flipped in the same change.

Requests that do *not* opt into ``include_usage`` must keep today's bytes: no
``usage`` key at all, on any chunk.
"""

import json

import pytest
from fastapi.testclient import TestClient

from mini_vllm.server.api_server import create_app
from tests.test_api_server import make_engine, sse_events

pytestmark = pytest.mark.usefixtures("tiny_model")


@pytest.fixture(scope="module")
def client(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as test_client:
        yield test_client


def _stream(client, path, payload):
    with client.stream("POST", path, json={**payload, "stream": True}) as response:
        assert response.status_code == 200, response.read()
        events = list(sse_events(response))
    assert events[-1] == "[DONE]", events[-1]
    return events[:-1]


def test_every_pre_usage_chunk_carries_usage_null(client):
    """Chat stream: 1 trailing usage object, ``usage is None`` on all the rest."""
    chunks = _stream(
        client,
        "/v1/chat/completions",
        {
            "messages": [{"role": "user", "content": "w3 w4 w5"}],
            "max_tokens": 2,
            "temperature": 0,
            "stream_options": {"include_usage": True},
        },
    )
    assert len(chunks) >= 2, [list(c) for c in chunks]
    # The whole-request usage chunk is last and carries no choice.
    assert chunks[-1]["choices"] == []
    assert isinstance(chunks[-1]["usage"], dict)
    # ...and every earlier chunk has the key, nulled.
    assert all("usage" in c for c in chunks[:-1]), [
        sorted(c) for c in chunks[:-1] if "usage" not in c
    ]
    assert all(c["usage"] is None for c in chunks[:-1]), [
        c["usage"] for c in chunks[:-1] if c["usage"] is not None
    ]


def test_completion_stream_also_carries_usage_null(client):
    """Completions stream (n=2): same shape rule, one usage chunk at the end."""
    chunks = _stream(
        client,
        "/v1/completions",
        {
            "prompt": "w1 w2",
            "max_tokens": 3,
            "temperature": 0,
            "n": 2,
            "stream_options": {"include_usage": True},
        },
    )
    usage_chunks = [c for c in chunks if c.get("usage") is not None]
    assert len(usage_chunks) == 1, f"expected 1 usage chunk, got {len(usage_chunks)}"
    assert usage_chunks[0] is chunks[-1]
    assert chunks[-1]["choices"] == []
    assert all("usage" in c for c in chunks[:-1]), [
        sorted(c) for c in chunks[:-1] if "usage" not in c
    ]
    assert all(c["usage"] is None for c in chunks[:-1])


def test_streams_without_include_usage_omit_the_key_entirely(client):
    """Opting out keeps today's bytes: no ``usage`` key on any chunk."""
    for path, payload in (
        (
            "/v1/chat/completions",
            {"messages": [{"role": "user", "content": "w3 w4 w5"}], "max_tokens": 2, "temperature": 0},
        ),
        (
            "/v1/completions",
            {"prompt": "w1 w2", "max_tokens": 2, "temperature": 0},
        ),
    ):
        chunks = _stream(client, path, payload)
        assert chunks, path
        assert all("usage" not in c for c in chunks), (path, [sorted(c) for c in chunks])

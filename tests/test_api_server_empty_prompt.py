"""A zero-token prompt is refused BEFORE the status line on /v1/completions.

``StreamingResponse`` sends its status line before the first body byte, so a
prompt that only fails inside the engine can never be reported as a 4xx on the
streaming transport: the client gets HTTP 200, one ``type: engine_error`` frame
and a terminal ``[DONE]``, while the identical payload with ``stream=false``
gets a 400.  These tests pin the pre-flight refusal on both transports and, in
the other direction, pin every refusal and healthy path that must not move.

Four zero-token spellings exist and all four must agree: ``""``, ``" "`` (the
whitespace-only string the toy tokenizer also encodes to zero tokens),
``[[]]``, and a zero-token member inside an otherwise healthy batch.
"""

import copy
import json

import pytest
from fastapi.testclient import TestClient

from mini_vllm.engine.sequence import Sequence
from mini_vllm.server.api_server import create_app
from tests.test_api_server import make_engine

pytestmark = pytest.mark.usefixtures("tiny_model")

# The literal bytes produced by error_response(400, <engine message>) through
# http_error_handler, i.e. exactly what the streaming and non-streaming
# refusals must both emit.  Starlette's JSONResponse.render uses
# separators=(",", ":") with ensure_ascii=False, hence no spaces.
ZERO_TOKEN_BODY = (
    b'{"error":{"message":"prompt must contain at least one token",'
    b'"type":"invalid_request_error"}}'
)

ZERO_TOKEN_SPELLINGS = ["", " ", [[]]]
# Batches must be shape-uniform (the schema union does not mix str and token
# lists in one batch), so the token-list variant uses a pure token-list batch.
ZERO_TOKEN_BATCH_SPELLINGS = [["w3 w4", ""], ["w3 w4", " "], [[3, 4], []]]
HEALTHY_PROMPT = "w3 w4 w5 w6 w7 w8 w9 w10 w11 w12"


def error_bytes(message: str) -> bytes:
    """The error envelope an HTTPException(detail=message) renders to."""
    return json.dumps(
        {"error": {"message": message, "type": "invalid_request_error"}},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


def sse_events(response) -> list:
    events = []
    for line in response.iter_lines():
        if not line or not line.startswith("data: "):
            continue
        payload = line[len("data: ") :]
        events.append("[DONE]" if payload == "[DONE]" else json.loads(payload))
    return events


@pytest.fixture(scope="module")
def client(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as test_client:
        yield test_client


def post(client, prompt, stream):
    return client.post(
        "/v1/completions", json={"prompt": prompt, "max_tokens": 2, "stream": stream}
    )


def assert_refused(response, label: str) -> None:
    """The one refusal shape every zero-token spelling must produce."""
    body = response.content
    assert response.status_code == 400, (label, response.status_code, body[:400])
    assert response.headers["content-type"].startswith("application/json"), (
        label,
        response.headers["content-type"],
    )
    assert body == ZERO_TOKEN_BODY, (label, body)
    # No SSE frame at all: the refusal happened before the status line.
    assert b"data:" not in body, (label, body)
    assert b"[DONE]" not in body, (label, body)
    assert b"engine_error" not in body, (label, body)


# --------------------------------------------------------------------------- #
# T1 -- the streaming transport, red as a STATUS/FRAME failure on base
# --------------------------------------------------------------------------- #
def test_t1_streaming_empty_string_is_a_400_with_no_sse_frame(client):
    response = post(client, "", True)
    assert_refused(response, "T1 prompt='' stream=true")


# --------------------------------------------------------------------------- #
# T2 -- both transports, byte-identical bodies (not merely equal statuses)
# --------------------------------------------------------------------------- #
def test_t2_non_streaming_and_streaming_agree_byte_for_byte(client):
    streaming = post(client, "", True)
    plain = post(client, "", False)
    assert_refused(streaming, "T2 prompt='' stream=true")
    assert_refused(plain, "T2 prompt='' stream=false")
    assert streaming.content == plain.content
    assert streaming.headers["content-type"] == plain.headers["content-type"]


# --------------------------------------------------------------------------- #
# T3 -- all four spellings, both transports, no partial 200 for a batch
# --------------------------------------------------------------------------- #
def test_t3_every_zero_token_spelling_agrees_on_status_and_bytes(client):
    for spelling in ZERO_TOKEN_SPELLINGS:
        bodies = []
        for stream in (True, False):
            response = post(client, spelling, stream)
            assert_refused(response, f"T3 {spelling!r} stream={stream}")
            bodies.append(response.content)
        assert bodies[0] == bodies[1], spelling

    for spelling in ZERO_TOKEN_BATCH_SPELLINGS:
        bodies = []
        for stream in (True, False):
            response = post(client, spelling, stream)
            assert_refused(response, f"T3 batch {spelling!r} stream={stream}")
            # The healthy sibling must NOT have been streamed: no partial 200.
            assert b"text_completion" not in response.content, (spelling, response.content[:400])
            bodies.append(response.content)
        assert bodies[0] == bodies[1], spelling


# --------------------------------------------------------------------------- #
# T4 -- negative controls: every pre-existing refusal keeps its exact bytes
# --------------------------------------------------------------------------- #
def test_t4_negative_controls_keep_their_exact_pre_change_bytes(client):
    # An over-length prompt keeps its own message (the bounds/length branches
    # still win for their class, i.e. the new branch did not shadow them).
    # Both controls use a PURE shape: the schema union is
    # ``str | list[str] | list[int] | list[list[int]]``, so a mixed batch such
    # as ``["w3 w4", [1] * 129]`` is itself a schema error ("prompt.str: ...")
    # and would not exercise the branch under test.
    too_long = post(client, [[1] * 129], False)
    assert too_long.status_code == 400
    assert too_long.content == error_bytes("prompt has 129 tokens, max_model_len is 128")

    # An out-of-vocabulary token id keeps its own message.
    bad_id = post(client, [[999999]], False)
    assert bad_id.status_code == 400
    assert bad_id.content == error_bytes(
        "prompt token id 999999 is outside the model vocabulary [0, 128)"
    )

    # The empty prompt LIST keeps its distinct message.
    empty_list = post(client, [], False)
    assert empty_list.status_code == 400
    assert empty_list.content == error_bytes("prompt must not be empty")

    # The chat surface's own zero-token refusal is untouched, on both transports.
    empty_messages = client.post("/v1/chat/completions", json={"messages": []})
    assert empty_messages.status_code == 400
    assert empty_messages.content == error_bytes("messages must not be empty")

    engine = client.app.state.engine

    class EmptyTemplateTokenizer:
        """Delegates to the real tokenizer, but its chat template renders to ''."""

        def __init__(self, inner):
            self._inner = inner

        def __getattr__(self, name):
            return getattr(self._inner, name)

        def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True, **kwargs):
            return ""

    stub = EmptyTemplateTokenizer(engine.tokenizer)
    # shutdown_engine=False: this app shares the module-scoped client's engine,
    # so it must not shut it down when its TestClient exits.
    stub_app = create_app(
        engine, stub, served_model_name="tiny", default_max_tokens=2, shutdown_engine=False
    )
    with TestClient(stub_app) as stub_client:
        payload = {"messages": [{"role": "user", "content": "w3 w4"}], "max_tokens": 2}
        chat_plain = stub_client.post("/v1/chat/completions", json=payload)
        chat_stream = stub_client.post("/v1/chat/completions", json={**payload, "stream": True})
    expected_chat = error_bytes("the chat template produced an empty prompt")
    assert chat_plain.status_code == 400 and chat_plain.content == expected_chat
    assert chat_stream.status_code == 400 and chat_stream.content == expected_chat
    assert b"data:" not in chat_stream.content

    # ... and an empty message CONTENT is not that state: the transcript
    # fallback always appends "assistant: ", so the prompt is non-empty and the
    # request is served.  The chat surface must not be re-routed to a refusal.
    empty_content = client.post(
        "/v1/chat/completions",
        json={"messages": [{"role": "user", "content": ""}], "max_tokens": 2, "temperature": 0},
    )
    assert empty_content.status_code == 200
    assert empty_content.json()["choices"][0]["message"]["role"] == "assistant"


# --------------------------------------------------------------------------- #
# T5 -- healthy paths unmoved
# --------------------------------------------------------------------------- #
def test_t5_healthy_paths_are_unmoved(client):
    plain = client.post(
        "/v1/completions",
        json={"prompt": HEALTHY_PROMPT, "max_tokens": 4, "temperature": 0},
    )
    assert plain.status_code == 200
    body = plain.json()
    assert body["choices"][0]["text"].strip() != ""
    assert body["usage"]["prompt_tokens"] > 0

    response = client.post(
        "/v1/completions",
        json={"prompt": HEALTHY_PROMPT, "max_tokens": 4, "temperature": 0, "stream": True},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = sse_events(response)
    assert events[-1] == "[DONE]"
    chunks = [event for event in events if isinstance(event, dict)]
    assert chunks, events
    assert not any("error" in chunk for chunk in chunks), chunks
    assert any(chunk["choices"][0]["text"] for chunk in chunks), chunks


# --------------------------------------------------------------------------- #
# Anti-cheat (proposal T5): the refusal must not reach the engine at all.
# Deliberately asserts NO status, so it is green before and after the patch:
# it kills the implementation that admits the request, lets the engine raise
# and converts that error into a 400 afterwards.
# --------------------------------------------------------------------------- #
def test_the_refused_request_never_touches_the_engine_and_a_later_one_succeeds(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as fresh_client:
        healthy = {"prompt": "w3 w4", "max_tokens": 2, "temperature": 0}
        assert fresh_client.post("/v1/completions", json=healthy).status_code == 200

        stats0 = engine.stats()
        # copy.copy of an itertools.count peeks the next id without advancing it.
        seq_next0 = next(copy.copy(Sequence.counter))

        post(fresh_client, [[]], True)

        assert engine.is_fatal() is False
        assert engine.stats()["requests"] == stats0["requests"]
        assert engine.stats()["active_requests"] == 0
        assert engine._requests == {}
        assert engine._seq_to_request == {}
        assert engine.stats()["num_free_kvcache_blocks"] == stats0["num_free_kvcache_blocks"]
        assert next(copy.copy(Sequence.counter)) == seq_next0

        # Nothing was stranded: a later request on the same engine still works.
        again = fresh_client.post("/v1/completions", json=healthy)
        assert again.status_code == 200
        assert again.json()["choices"][0]["text"].strip() != ""

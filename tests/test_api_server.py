import json

import pytest
from fastapi.testclient import TestClient

from mini_vllm import AsyncLLMEngine
from mini_vllm.server.api_server import create_app
from tests.test_engine_e2e import hf_greedy

pytestmark = pytest.mark.usefixtures("tiny_model")


def make_engine(tiny_model, **overrides):
    kwargs = dict(
        device="cpu",
        dtype="float32",
        max_model_len=128,
        max_num_seqs=4,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )
    kwargs.update(overrides)
    return AsyncLLMEngine(tiny_model, **kwargs)


@pytest.fixture(scope="module")
def client(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as test_client:
        yield test_client


def sse_events(response):
    events = []
    for line in response.iter_lines():
        if not line or not line.startswith("data: "):
            continue
        payload = line[len("data: ") :]
        if payload == "[DONE]":
            events.append("[DONE]")
        else:
            events.append(json.loads(payload))
    return events


def test_root_and_health(client):
    root = client.get("/").json()
    assert root["model"] == "tiny"
    assert "/v1/completions" in root["endpoints"]
    health = client.get("/health").json()
    assert health["status"] == "ok"
    assert health["uptime"] >= 0


def test_version(client):
    body = client.get("/version").json()
    assert body["model"] == "tiny"
    assert body["version"].count(".") == 2


def test_models_endpoint(client, tiny_model):
    data = client.get("/v1/models").json()["data"]
    assert len(data) == 1
    assert data[0]["id"] == "tiny"
    assert data[0]["root"] == tiny_model

    single = client.get("/v1/models/tiny")
    assert single.status_code == 200
    assert single.json()["id"] == "tiny"
    assert client.get("/v1/models/unknown").status_code == 404


def test_tokenize_and_detokenize(client, tokenizer):
    text = "w3 w4 w5"
    ids = tokenizer.encode(text, add_special_tokens=False)
    body = client.post("/v1/tokenize", json={"prompt": text}).json()
    assert body["tokens"] == ids
    assert body["count"] == len(ids)

    back = client.post("/v1/detokenize", json={"tokens": ids}).json()
    assert back["text"] == text


def test_tokenize_accepts_a_list_of_prompts(client, tokenizer):
    body = client.post("/v1/tokenize", json={"prompt": ["w3 w4", "w5"]}).json()
    assert body["tokens"] == [
        tokenizer.encode("w3 w4", add_special_tokens=False),
        tokenizer.encode("w5", add_special_tokens=False),
    ]
    assert body["count"] == 3


def test_one_element_batch_keeps_the_batch_shape(client, tokenizer):
    """A batch of one must not collapse into the single-string response shape.

    Both forms report the same ``count``, so only the shape of ``tokens``
    distinguishes them; deriving it from the prompt count instead of the
    request shape made a client iterating ``tokens`` receive ints for n == 1.
    """
    ids = tokenizer.encode("w3 w4", add_special_tokens=False)
    one = client.post("/v1/tokenize", json={"prompt": ["w3 w4"]}).json()
    two = client.post("/v1/tokenize", json={"prompt": ["w3 w4", "w5"]}).json()
    single = client.post("/v1/tokenize", json={"prompt": "w3 w4"}).json()

    assert one["tokens"] == [ids]
    assert one["count"] == len(ids) == two["count"] - 1
    assert len(two["tokens"]) == 2 and all(isinstance(t, list) for t in two["tokens"])
    assert single["tokens"] == ids
    assert isinstance(single["tokens"][0], int)


def test_tokenize_of_an_empty_batch(client):
    body = client.post("/v1/tokenize", json={"prompt": []}).json()
    assert body["tokens"] == []
    assert body["count"] == 0


def test_completion_matches_reference_greedy(client, tiny_model, prompt_ids):
    response = client.post(
        "/v1/completions",
        json={"model": "tiny", "prompt": "w3 w4 w5 w6 w7 w8 w9 w10 w11 w12", "max_tokens": 5, "temperature": 0},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["object"] == "text_completion"
    assert body["model"] == "tiny"
    choice = body["choices"][0]
    assert choice["finish_reason"] == "length"
    assert choice["index"] == 0

    expected = hf_greedy(tiny_model, prompt_ids, 5)
    assert client.post(
        "/v1/tokenize", json={"prompt": choice["text"]}
    ).json()["tokens"] == expected
    assert body["usage"] == {
        "prompt_tokens": len(prompt_ids),
        "completion_tokens": 5,
        "total_tokens": len(prompt_ids) + 5,
    }


def test_completion_accepts_token_ids(client, tiny_model, prompt_ids):
    response = client.post(
        "/v1/completions",
        json={"prompt": prompt_ids, "max_tokens": 3, "temperature": 0},
    )
    assert response.status_code == 200
    assert response.json()["usage"]["prompt_tokens"] == len(prompt_ids)


def test_completion_with_multiple_prompts(client, tiny_model):
    prompts = ["w3 w4 w5", "w20 w21 w22"]
    response = client.post(
        "/v1/completions",
        json={"prompt": prompts, "max_tokens": 4, "temperature": 0},
    )
    assert response.status_code == 200
    choices = response.json()["choices"]
    assert [c["index"] for c in choices] == [0, 1]

    for prompt, choice in zip(prompts, choices):
        ids = client.post("/v1/tokenize", json={"prompt": prompt}).json()["tokens"]
        assert client.post("/v1/tokenize", json={"prompt": choice["text"]}).json()["tokens"] == hf_greedy(
            tiny_model, ids, 4
        )


def test_completion_streaming(client, tiny_model, prompt_ids):
    with client.stream(
        "POST",
        "/v1/completions",
        json={"prompt": "w3 w4 w5 w6 w7 w8 w9 w10 w11 w12", "max_tokens": 4, "temperature": 0, "stream": True},
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = sse_events(response)

    assert events[-1] == "[DONE]"
    chunks = events[:-1]
    assert len(chunks) == 4
    assert chunks[-1]["choices"][0]["finish_reason"] == "length"
    assert all(c["choices"][0]["finish_reason"] is None for c in chunks[:-1])

    text = "".join(c["choices"][0]["text"] for c in chunks)
    assert client.post("/v1/tokenize", json={"prompt": text}).json()["tokens"] == hf_greedy(tiny_model, prompt_ids, 4)


def test_completion_stream_includes_usage_when_requested(client):
    with client.stream(
        "POST",
        "/v1/completions",
        json={"prompt": "w3 w4", "max_tokens": 2, "temperature": 0, "stream": True, "stream_options": {"include_usage": True}},
    ) as response:
        chunks = [e for e in sse_events(response) if e != "[DONE]"]

    usage_chunks = [c for c in chunks if c.get("usage")]
    assert len(usage_chunks) == 1
    assert usage_chunks[0]["usage"]["total_tokens"] > 0


def test_chat_completion(client):
    response = client.post(
        "/v1/chat/completions",
        json={
            "model": "tiny",
            "messages": [{"role": "user", "content": "w3 w4 w5"}],
            "max_tokens": 4,
            "temperature": 0,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["object"] == "chat.completion"
    message = body["choices"][0]["message"]
    assert message["role"] == "assistant"
    assert body["choices"][0]["finish_reason"] == "length"
    assert body["usage"]["completion_tokens"] == 4


def test_chat_completion_streams_role_first(client):
    with client.stream(
        "POST",
        "/v1/chat/completions",
        json={"messages": [{"role": "user", "content": "w3 w4 w5"}], "max_tokens": 3, "temperature": 0, "stream": True},
    ) as response:
        assert response.status_code == 200
        events = sse_events(response)

    assert events[-1] == "[DONE]"
    chunks = events[:-1]
    assert chunks[0]["object"] == "chat.completion.chunk"
    assert chunks[0]["choices"][0]["delta"] == {"role": "assistant", "content": ""}
    assert chunks[-1]["choices"][0]["finish_reason"] == "length"
    text = "".join(c["choices"][0]["delta"].get("content", "") for c in chunks)
    assert text


def test_chat_completion_requires_messages(client):
    assert client.post("/v1/chat/completions", json={"messages": [], "max_tokens": 2}).status_code == 400


def chat(client, content, max_tokens=4):
    return client.post(
        "/v1/chat/completions",
        json={
            "messages": [{"role": "user", "content": content}],
            "max_tokens": max_tokens,
            "temperature": 0,
        },
    )


def test_chat_content_parts_flatten_to_the_text_they_name(client):
    """The list form must answer what the equivalent string answers.

    All four accepted spellings name the same text, so the greedy answer has to
    be identical; a part list that silently loses text would still return 200
    with a different completion.
    """
    plain = chat(client, "w3 w4 w5")
    assert plain.status_code == 200
    expected = plain.json()["choices"][0]["message"]["content"]

    spellings = {
        "split": [{"type": "text", "text": "w3 "}, {"type": "text", "text": "w4 w5"}],
        "input_text": [{"type": "input_text", "text": "w3 w4 w5"}],
        "null_text": [{"type": "text", "text": None}, {"type": "text", "text": "w3 w4 w5"}],
        "untyped": [{"text": "w3 w4 w5"}],
    }
    for name, content in spellings.items():
        response = chat(client, content)
        assert response.status_code == 200, (name, response.json())
        assert response.json()["choices"][0]["message"]["content"] == expected, name


def test_chat_refuses_a_content_part_it_cannot_serve(client):
    """A part with no serving path must be refused, not dropped.

    Dropping it answered an image-only request 200 from an *empty* user turn --
    the completion looked normal because nothing downstream can tell the
    difference -- and the mixed text+image form answered as if the image had not
    been sent.  Both are now the documented 400 (README: 非法参数返回 400).
    """
    for content in (
        [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA"}}],
        [
            {"type": "text", "text": "what is in this picture?"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA"}},
        ],
    ):
        response = chat(client, content, max_tokens=2)
        assert response.status_code == 400, response.json()
        error = response.json()["error"]
        assert error["type"] == "invalid_request_error"
        assert "image_url" in error["message"]


def test_chat_refuses_a_non_string_text_part(client):
    """A truthy non-str ``text`` used to reach ``"".join`` and surface as 500.

    The request is schema-accepted (``list[dict[str, Any]]``) and the client sent
    a malformed field, so the answer belongs at the 400 door like every other
    invalid parameter -- not at the 500 handler that means the server broke.
    """
    response = chat(client, [{"type": "text", "text": 7}], max_tokens=2)
    assert response.status_code == 400, response.json()
    error = response.json()["error"]
    assert error["type"] == "invalid_request_error"
    assert "text" in error["message"]
    assert "int" in error["message"]


def test_a_non_object_content_part_is_still_rejected_by_the_schema(client):
    response = chat(client, [123], max_tokens=2)
    assert response.status_code == 400
    assert "messages.0.content.str" in response.json()["error"]["message"]


def test_stop_string_is_honoured(client, tiny_model, prompt_ids):
    greedy = client.post(
        "/v1/completions",
        json={"prompt": "w3 w4 w5 w6 w7 w8 w9 w10 w11 w12", "max_tokens": 8, "temperature": 0},
    ).json()["choices"][0]["text"]
    stop = greedy[:4]

    body = client.post(
        "/v1/completions",
        json={"prompt": "w3 w4 w5 w6 w7 w8 w9 w10 w11 w12", "max_tokens": 8, "temperature": 0, "stop": [stop]},
    ).json()
    assert body["choices"][0]["finish_reason"] == "stop"
    assert stop not in body["choices"][0]["text"]


def test_prompt_longer_than_max_model_len_is_rejected(client):
    response = client.post("/v1/completions", json={"prompt": "w3 " * 200, "max_tokens": 2})
    assert response.status_code == 400
    assert "max_model_len" in response.json()["error"]["message"]


def test_empty_prompt_is_rejected(client):
    assert client.post("/v1/completions", json={"prompt": [], "max_tokens": 2}).status_code == 400


def test_invalid_sampling_params_are_rejected(client):
    assert client.post("/v1/completions", json={"prompt": "w3", "max_tokens": 0}).status_code == 400
    assert client.post("/v1/completions", json={"prompt": "w3", "temperature": -1}).status_code == 400


def test_multiple_choices_greedy_are_identical(client):
    body = client.post(
        "/v1/completions",
        json={"prompt": "w3 w4 w5", "max_tokens": 3, "temperature": 0, "n": 2},
    ).json()
    assert [c["index"] for c in body["choices"]] == [0, 1]
    assert body["choices"][0]["text"] == body["choices"][1]["text"]
    # The prompt is billed once, not once per candidate.
    assert body["usage"]["completion_tokens"] == 6


def test_multiple_choices_are_independent_samples(client):
    body = client.post(
        "/v1/completions",
        json={"prompt": "w3 w4 w5", "max_tokens": 6, "temperature": 1.2, "n": 4, "ignore_eos": True},
    ).json()
    assert [c["index"] for c in body["choices"]] == [0, 1, 2, 3]
    assert body["usage"]["completion_tokens"] == 24
    assert body["usage"]["prompt_tokens"] < 20


def test_multiple_choices_with_batched_prompts(client):
    body = client.post(
        "/v1/completions",
        json={"prompt": ["w3 w4", "w20 w21"], "max_tokens": 2, "temperature": 0, "n": 2},
    ).json()
    assert [c["index"] for c in body["choices"]] == [0, 1, 2, 3]
    assert body["choices"][0]["text"] == body["choices"][1]["text"]
    assert body["choices"][2]["text"] == body["choices"][3]["text"]


def test_multiple_choices_streaming(client):
    with client.stream(
        "POST",
        "/v1/completions",
        json={"prompt": "w3 w4 w5", "max_tokens": 3, "temperature": 0, "n": 2, "stream": True},
    ) as response:
        events = sse_events(response)

    chunks = [e for e in events[:-1] if e["choices"]]
    indices = {c["choices"][0]["index"] for c in chunks}
    assert indices == {0, 1}
    for index in (0, 1):
        text = "".join(c["choices"][0]["text"] for c in chunks if c["choices"][0]["index"] == index)
        assert text
    assert events[-1] == "[DONE]"


def test_chat_multiple_choices(client):
    body = client.post(
        "/v1/chat/completions",
        json={"messages": [{"role": "user", "content": "w3 w4 w5"}], "max_tokens": 2, "temperature": 0, "n": 3},
    ).json()
    assert [c["index"] for c in body["choices"]] == [0, 1, 2]
    assert body["usage"]["completion_tokens"] == 6


def test_choice_count_out_of_range_is_rejected(client):
    assert client.post("/v1/completions", json={"prompt": "w3", "max_tokens": 2, "n": 0}).status_code == 400
    assert client.post("/v1/completions", json={"prompt": "w3", "max_tokens": 2, "n": 99}).status_code == 400


def test_metrics_exposes_counters(client):
    client.post("/v1/completions", json={"prompt": "w3 w4", "max_tokens": 2, "temperature": 0})
    text = client.get("/metrics").text
    assert "mini_vllm_requests_total" in text
    assert "mini_vllm_generation_tokens_total" in text
    assert "mini_vllm_kv_cache_usage_ratio" in text
    for line in text.splitlines():
        if line.startswith("mini_vllm_requests_total "):
            assert int(line.split()[1]) >= 1


def test_health_reports_a_dead_engine(tiny_model):
    """/health is a liveness probe: it must not say "ok" once the step loop died."""
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    # raise_server_exceptions=False so the unhandled engine error surfaces as a
    # response instead of being re-raised into the test by Starlette.
    with TestClient(app, raise_server_exceptions=False) as probe_client:
        healthy = probe_client.get("/health")
        assert healthy.status_code == 200
        assert healthy.json()["status"] == "ok"

        # Same state the step-thread crash handler records.
        engine._fatal = RuntimeError("step loop exploded")
        dead = probe_client.get("/health")
        assert dead.status_code == 503
        body = dead.json()
        assert body["status"] == "error"
        assert "step loop exploded" in body["detail"]
        assert body["uptime"] >= 0

        # Requests are refused instead of queueing for a thread that is gone.
        refused = probe_client.post("/v1/completions", json={"prompt": "w3", "max_tokens": 2})
        assert refused.status_code == 500


def test_api_key_is_enforced(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(
        engine,
        engine.tokenizer,
        served_model_name="tiny",
        api_key="s3cret",
    )
    with TestClient(app) as auth_client:
        assert auth_client.get("/v1/models").status_code == 401
        bad = auth_client.get("/v1/models", headers={"Authorization": "Bearer nope"})
        assert bad.status_code == 401
        assert bad.json()["error"]["code"] == "invalid_api_key"
        assert auth_client.get("/v1/models", headers={"Authorization": "Bearer s3cret"}).status_code == 200
        # Health checks stay open so orchestrators can probe without a key.
        assert auth_client.get("/health").status_code == 200


class RecordingTokenizer:
    """Delegates to a real tokenizer but records chat-template kwargs."""

    def __init__(self, inner, *, reject_unknown: bool = False):
        self._inner = inner
        self.chat_template = "{{ messages }}"
        self.calls: list[dict] = []
        self._reject_unknown = reject_unknown

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True, **kwargs):
        self.calls.append(kwargs)
        if kwargs and self._reject_unknown:
            raise TypeError("apply_chat_template() got an unexpected keyword argument")
        return "ask: " + messages[-1]["content"] + "\nanswer: "


def test_chat_template_kwargs_are_forwarded(tiny_model):
    engine = make_engine(tiny_model)
    tokenizer = RecordingTokenizer(engine.tokenizer)
    app = create_app(engine, tokenizer, served_model_name="tiny", default_max_tokens=2)
    with TestClient(app) as chat_client:
        response = chat_client.post(
            "/v1/chat/completions",
            json={
                "messages": [{"role": "user", "content": "w3 w4"}],
                "max_tokens": 2,
                "temperature": 0,
                "chat_template_kwargs": {"enable_thinking": False},
            },
        )
    assert response.status_code == 200
    assert tokenizer.calls == [{"enable_thinking": False}]


def test_unknown_chat_template_kwarg_falls_back(tiny_model):
    engine = make_engine(tiny_model)
    tokenizer = RecordingTokenizer(engine.tokenizer, reject_unknown=True)
    app = create_app(engine, tokenizer, served_model_name="tiny", default_max_tokens=2)
    with TestClient(app) as chat_client:
        response = chat_client.post(
            "/v1/chat/completions",
            json={
                "messages": [{"role": "user", "content": "w3 w4"}],
                "max_tokens": 2,
                "temperature": 0,
                "chat_template_kwargs": {"enable_thinking": False},
            },
        )
    assert response.status_code == 200
    assert tokenizer.calls == [{"enable_thinking": False}, {}]


def test_chat_without_template_still_works(client):
    # The tiny tokenizer has no chat_template: the plain-transcript fallback applies.
    body = client.post(
        "/v1/chat/completions",
        json={"messages": [{"role": "user", "content": "w3 w4"}], "max_tokens": 2, "temperature": 0},
    ).json()
    assert body["choices"][0]["message"]["role"] == "assistant"


def test_stream_usage_with_multiple_choices_is_billed_once(client):
    """``n>1`` + ``include_usage`` bills the prompt once, not once per choice.

    OpenAI's streaming contract is a *single* extra chunk before ``[DONE]``
    whose ``usage`` covers the whole request (``choices == []``).  Emitting one
    usage chunk per choice makes the prompt look billed ``n`` times and
    disagrees with the non-streaming response for the same request.
    """
    payload = {"prompt": "w3 w4 w5", "max_tokens": 2, "temperature": 0, "n": 2}
    non_stream = client.post("/v1/completions", json=payload)
    assert non_stream.status_code == 200
    expected = non_stream.json()["usage"]

    with client.stream(
        "POST",
        "/v1/completions",
        json={**payload, "stream": True, "stream_options": {"include_usage": True}},
    ) as response:
        events = list(sse_events(response))

    assert events[-1] == "[DONE]"
    chunks = events[:-1]
    usage_chunks = [c for c in chunks if c.get("usage") is not None]
    assert len(usage_chunks) == 1, f"expected 1 whole-request usage chunk, got {len(usage_chunks)}"
    usage_chunk = usage_chunks[0]
    assert usage_chunk["choices"] == []
    # Whole-request accounting must agree byte for byte with the non-stream
    # response: same prompt tokens (once), same total completion tokens.
    assert usage_chunk["usage"] == expected
    # ...and it lands immediately before [DONE], not interleaved between choices.
    assert chunks[-1] is usage_chunk

    streamed = "".join(
        c["choices"][0]["text"] for c in chunks if c.get("choices")
    )
    assert len(streamed) == len(non_stream.json()["choices"][0]["text"]) * 2


def test_chat_stream_usage_matches_non_stream_and_has_no_choice(client):
    """``include_usage`` on the chat stream must follow OpenAI's shape.

    The usage chunk is a *single* trailing chunk with ``choices == []`` whose
    usage covers the whole request.  Emitting it on a chunk that still carries
    a choice (with ``finish_reason`` null) both mis-shapes the stream and, for
    ``n > 1``, repeats ``prompt_tokens`` once per candidate.
    """
    payload = {
        "messages": [{"role": "user", "content": "w3 w4 w5"}],
        "max_tokens": 2,
        "temperature": 0,
        "n": 2,
    }
    non_stream = client.post("/v1/chat/completions", json=payload)
    assert non_stream.status_code == 200
    expected = non_stream.json()["usage"]

    with client.stream(
        "POST",
        "/v1/chat/completions",
        json={**payload, "stream": True, "stream_options": {"include_usage": True}},
    ) as response:
        events = list(sse_events(response))

    assert events[-1] == "[DONE]"
    chunks = events[:-1]
    usage_chunks = [c for c in chunks if c.get("usage") is not None]
    assert len(usage_chunks) == 1, f"expected 1 whole-request usage chunk, got {len(usage_chunks)}"
    usage_chunk = usage_chunks[0]
    assert usage_chunk["choices"] == []
    assert usage_chunk["usage"] == expected
    assert chunks[-1] is usage_chunk
    assert all("usage" not in c for c in chunks[:-1])

    # A single choice gets the same shape (choices == [] on the usage chunk).
    with client.stream(
        "POST",
        "/v1/chat/completions",
        json={**payload, "n": 1, "stream": True, "stream_options": {"include_usage": True}},
    ) as response:
        single = list(sse_events(response))
    single_usage = [c for c in single[:-1] if c.get("usage") is not None]
    assert len(single_usage) == 1
    assert single_usage[0]["choices"] == []


def test_top_k_zero_is_accepted_and_normalised(client):
    """``top_k=0`` is vLLM's preferred "disabled" spelling; the schema accepts
    it and the sampler treats it as "keep the whole row", so the HTTP layer
    must not turn it into a 400 at the validator."""
    payload = {"prompt": "w1 w2", "max_tokens": 2, "temperature": 0, "top_k": 0}
    for path, body in (
        ("/v1/completions", payload),
        ("/v1/completions", {**payload, "stream": True}),
        ("/v1/chat/completions", {**payload, "messages": [{"role": "user", "content": "w1 w2"}]}),
    ):
        response = client.post(path, json=body)
        assert response.status_code == 200, (path, response.text)

    # Values below -1 stay rejected, with the shaped 400 body.
    bad = client.post("/v1/completions", json={**payload, "top_k": -2})
    assert bad.status_code == 400
    assert bad.json()["error"]["type"] == "invalid_request_error"


def test_min_tokens_is_forwarded_from_the_request_body(client):
    """README advertises ``min_tokens``; it must reach SamplingParams instead of
    being silently swallowed by the lenient schema's ``model_extra``."""
    from mini_vllm.sampling_params import SamplingParams
    from mini_vllm.server.api_server import _build_sampling_params
    from mini_vllm.server.protocol import ChatCompletionRequest, CompletionRequest

    completion = _build_sampling_params(
        CompletionRequest(prompt="hi", max_tokens=16, min_tokens=5), 8, None, None
    )
    chat = _build_sampling_params(
        ChatCompletionRequest(messages=[{"role": "user", "content": "hi"}], max_tokens=16, min_tokens=5),
        8,
        None,
        None,
    )
    assert isinstance(completion, SamplingParams) and completion.min_tokens == 5
    assert chat.min_tokens == 5

    # ``min_tokens > max_tokens`` is still rejected, now as a shaped 400.
    conflict = client.post("/v1/completions", json={"prompt": "w1", "max_tokens": 4, "min_tokens": 9})
    assert conflict.status_code == 400


def test_stop_cap_is_enforced_on_both_endpoints(client):
    """A runaway ``stop``/``stop_token_ids`` list is refused with the shaped 400.

    Both request models carry the fields (``protocol.py``), and both handlers
    funnel into ``_build_sampling_params``, so the cap must be reported
    identically on the completions and the chat door -- as a client error, not
    as a 500 from inside the engine.
    """
    too_many_stops = [f"w{i} " for i in range(5)]
    too_many_ids = list(range(129))
    for path, base in (
        ("/v1/completions", {"prompt": "w1 w2"}),
        ("/v1/chat/completions", {"messages": [{"role": "user", "content": "w1 w2"}]}),
    ):
        for field, value in (("stop", too_many_stops), ("stop_token_ids", too_many_ids)):
            body = {**base, "max_tokens": 2, "temperature": 0, field: value}
            response = client.post(path, json=body)
            assert response.status_code == 400, (path, field, response.text)
            error = response.json()["error"]
            assert error["type"] == "invalid_request_error"
            assert "at most" in error["message"]


def test_stop_within_the_cap_still_finishes(client):
    """Back-compat: four sequences is the documented OpenAI limit and must work."""
    prompt = "w3 w4 w5 w6 w7 w8 w9 w10 w11 w12"
    greedy = client.post(
        "/v1/completions", json={"prompt": prompt, "max_tokens": 8, "temperature": 0}
    ).json()["choices"][0]["text"]
    stop = greedy[:4]

    body = client.post(
        "/v1/completions",
        json={
            "prompt": prompt,
            "max_tokens": 8,
            "temperature": 0,
            "stop": [stop, "zzz", "qqq", "yyy"],
        },
    ).json()
    assert body["choices"][0]["finish_reason"] == "stop"
    assert stop not in body["choices"][0]["text"]

"""A token-id field must be an int, not something pydantic can turn into one.

``SamplingParams`` refuses a ``bool`` or a ``str`` entry in ``stop_token_ids``
(``mini_vllm/sampling_params.py:187-206``) precisely because both have an
obvious integer reading, and silently stopping on token 1 -- or embedding ids
1/0 from a tokenized prompt of booleans -- is a stop condition the caller never
asked for, reported as a normal 200.

That refusal is dead for every HTTP route: the request schema declares the
fields as ``list[int]``, so pydantic's lax mode has already rewritten ``True``
to ``1`` and ``"7"`` to ``7`` before ``SamplingParams`` ever sees the list.  The
door that could refuse the payload is the schema, so the token-id arms are
declared strictly here and nothing else changes.
"""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from mini_vllm import AsyncLLMEngine
from mini_vllm.server.api_server import create_app
from mini_vllm.server.protocol import (
    ChatCompletionRequest,
    CompletionRequest,
    DetokenizeRequest,
)

pytestmark = pytest.mark.usefixtures("tiny_model")


@pytest.fixture()
def client(tiny_model):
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
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


# --- the schema is the door that was letting the value through -----------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"prompt": "w3", "stop_token_ids": [True]},
        {"prompt": "w3", "stop_token_ids": ["7"]},
        {"prompt": [[True, False]]},
        {"prompt": [["3", "4"]]},
        {"prompt": [True]},
    ],
    ids=["bool-stop-id", "str-stop-id", "bool-pair", "str-pair", "bool-flat"],
)
def test_completion_token_ids_are_strict(kwargs):
    with pytest.raises(ValidationError):
        CompletionRequest(**kwargs)


def test_chat_stop_token_ids_are_strict():
    with pytest.raises(ValidationError):
        ChatCompletionRequest(
            messages=[{"role": "user", "content": "w3"}], stop_token_ids=[True]
        )


@pytest.mark.parametrize("tokens", [[True], ["7"], [3.0]], ids=["bool", "str", "float"])
def test_detokenize_tokens_are_strict(tokens):
    with pytest.raises(ValidationError):
        DetokenizeRequest(tokens=tokens)


# --- the same values on the wire are a typed client error ----------------------


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/v1/completions", {"prompt": "w3", "max_tokens": 2, "stop_token_ids": [True]}),
        ("/v1/completions", {"prompt": [[True, False]], "max_tokens": 2}),
        ("/v1/detokenize", {"tokens": [True]}),
    ],
    ids=["bool-stop-id", "bool-prompt", "detokenize-bool"],
)
def test_wire_token_id_values_are_a_400(client, path, body):
    response = client.post(path, json=body)
    assert response.status_code == 400, response.text
    assert response.json()["error"]["type"] == "invalid_request_error"


def test_wire_chat_stop_token_ids_are_a_400(client):
    response = client.post(
        "/v1/chat/completions",
        json={
            "messages": [{"role": "user", "content": "w3"}],
            "max_tokens": 2,
            "stop_token_ids": [True],
        },
    )
    assert response.status_code == 400, response.text
    assert response.json()["error"]["type"] == "invalid_request_error"


# --- plain ints and text prompts must keep working ----------------------------


def test_integer_stop_id_still_reaches_the_engine(client):
    response = client.post(
        "/v1/completions",
        json={"prompt": "w3", "max_tokens": 16, "stop_token_ids": [7]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["choices"][0]["finish_reason"] == "stop"


def test_text_and_integer_prompts_still_answer(client):
    text = client.post("/v1/completions", json={"prompt": "w3 w4", "max_tokens": 2})
    assert text.status_code == 200, text.text
    tokens = client.post("/v1/completions", json={"prompt": [[3, 4]], "max_tokens": 2})
    assert tokens.status_code == 200, tokens.text
    detokenized = client.post("/v1/detokenize", json={"tokens": [3, 4]})
    assert detokenized.status_code == 200, detokenized.text

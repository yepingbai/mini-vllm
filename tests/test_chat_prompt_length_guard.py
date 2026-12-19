"""Pin the ``/v1/chat/completions`` prompt-length guard.

MARKER: chat-prompt-length-guard-141

``/v1/completions`` rejects a prompt whose tokenized length reaches
``max_model_len`` with a 400 and an explicit message (see
``test_prompt_longer_than_max_model_len_is_rejected``).  The chat endpoint
renders its messages through ``tokenizer.apply_chat_template`` first, so it
needs its own guard (``mini_vllm/server/api_server.py:404``).

Without that guard a long chat prompt is admitted: ``Scheduler._finish_reason``
then computes a negative length budget, so the client gets HTTP 200 with an
*empty* completion and ``finish_reason == "length"`` -- silent truncation
instead of the documented 400, on the default client path (a plain POST, no
special options and no unusual config).
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm import AsyncLLMEngine
from mini_vllm.server.api_server import create_app

pytestmark = pytest.mark.usefixtures("tiny_model")

MAX_MODEL_LEN = 128
#: The toy tokenizer is whitespace based, so this renders to > 200 prompt tokens.
LONG_PROMPT = "w3 " * 200


@pytest.fixture(scope="module")
def client(tiny_model):
    engine = AsyncLLMEngine(
        tiny_model,
        device="cpu",
        dtype="float32",
        max_model_len=MAX_MODEL_LEN,
        max_num_seqs=4,
        max_num_batched_tokens=MAX_MODEL_LEN,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app) as test_client:
        yield test_client


def test_chat_prompt_at_max_model_len_is_rejected_with_400(client):
    response = client.post(
        "/v1/chat/completions",
        json={
            "messages": [{"role": "user", "content": LONG_PROMPT}],
            "max_tokens": 2,
            "temperature": 0,
        },
    )
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["type"] == "invalid_request_error"
    assert "max_model_len" in body["error"]["message"]
    assert f"max_model_len is {MAX_MODEL_LEN}" in body["error"]["message"]

    # Control: the same endpoint still serves a prompt that fits, so the guard
    # is a length check and not a blanket rejection of chat requests.
    ok = client.post(
        "/v1/chat/completions",
        json={"messages": [{"role": "user", "content": "w3 w4 w5"}], "max_tokens": 2, "temperature": 0},
    )
    assert ok.status_code == 200
    assert ok.json()["object"] == "chat.completion"

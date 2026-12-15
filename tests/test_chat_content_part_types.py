"""A content part whose ``text`` is not a string is a 400, never a masked 500.

``ChatMessage.text`` flattens OpenAI content parts with ``part.get("text", "") or ""``
and lets ``"".join`` decide whether the value was a string.  A part such as
``{"type": "text", "text": 123}`` therefore parses, passes ``messages``
validation, and only explodes inside the endpoint handler, where the generic
``Exception`` handler turns it into ``500 {"type": "server_error"}`` with the
message masked to "internal server error" and a full traceback logged.

The request is the client's mistake, not a dead engine: it must answer
``400 invalid_request_error`` with a message that names the constraint, so an
OpenAI client does not retry a permanently invalid body and the log does not
collect a traceback per bad request.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm import AsyncLLMEngine
from mini_vllm.server.api_server import create_app
from mini_vllm.server.protocol import ChatMessage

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


def _post(client, content):
    return client.post(
        "/v1/chat/completions",
        json={
            "model": "tiny",
            "messages": [{"role": "user", "content": content}],
            "max_tokens": 2,
            "temperature": 0,
        },
    )


def test_a_non_string_text_part_is_a_client_error(client):
    response = _post(client, [{"type": "text", "text": 123}])
    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["type"] == "invalid_request_error"
    assert "server_error" not in response.text


def test_a_non_string_text_part_without_type_is_a_client_error(client):
    # The ``type``-less part takes the first branch of ``text()`` but reaches the
    # same ``"".join``, so it has to be refused the same way.
    response = _post(client, [{"text": 123}])
    assert response.status_code == 400, response.text
    assert response.json()["error"]["type"] == "invalid_request_error"


def test_text_refuses_a_non_string_part_before_the_join():
    message = ChatMessage(role="user", content=[{"type": "text", "text": 123}])
    with pytest.raises(ValueError, match="text"):
        message.text()


def test_a_string_text_part_still_renders(client):
    # Control: the well-formed shape must keep working through the same path.
    message = ChatMessage(role="user", content=[{"type": "text", "text": "w3 w4 w5"}])
    assert message.text() == "w3 w4 w5"
    response = _post(client, [{"type": "text", "text": "w3 w4 w5"}])
    assert response.status_code == 200, response.text
    assert response.json()["choices"][0]["message"]["role"] == "assistant"

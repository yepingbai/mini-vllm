"""A non-streaming client that hangs up must stop the work, not just the socket.

``StreamingResponse`` notices a dead peer on its next body write; a plain JSON
handler writes nothing until the request is already finished, so nothing asks
the transport whether the caller is still there.  These tests drive the real
ASGI app over a transport whose ``receive`` reports ``http.disconnect`` at a
deadline, on a real (tiny) engine whose step is slowed down so the disconnect
lands in the middle of the decode.
"""

import asyncio
import json
import time

import pytest

from mini_vllm import AsyncLLMEngine
from mini_vllm.engine.llm_engine import LLMEngine
from mini_vllm.server.api_server import create_app

pytestmark = pytest.mark.usefixtures("tiny_model")

#: Long enough that a disconnect at 50 ms lands ~20 steps before the end.
MAX_TOKENS = 100
STEP_SLEEP = 0.01
DISCONNECT_AFTER = 0.05


def make_engine(tiny_model):
    return AsyncLLMEngine(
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


@pytest.fixture()
def slow_steps(monkeypatch):
    """One decode step costs ~10 ms, so a 100-token request spans ~1 s."""
    original = LLMEngine.step

    def step(self):
        time.sleep(STEP_SLEEP)
        return original(self)

    monkeypatch.setattr(LLMEngine, "step", step)


async def _post(app, path: str, body: dict, disconnect_after: float):
    """Drive one POST through the ASGI app; the peer vanishes at a deadline."""
    payload = json.dumps(body).encode()
    state = {"complete": False, "deadline": 0.0}
    messages = []

    async def receive():
        loop = asyncio.get_running_loop()
        if not state["complete"]:
            state["complete"] = True
            state["deadline"] = loop.time() + disconnect_after
            return {"type": "http.request", "body": payload, "more_body": False}
        delay = state["deadline"] - loop.time()
        if delay > 0:  # block like a real transport; is_disconnected() cancels it
            await asyncio.sleep(delay)
        return {"type": "http.disconnect"}

    async def send(message):
        messages.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"testserver"),
            (b"content-type", b"application/json"),
            (b"content-length", str(len(payload)).encode()),
        ],
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 80),
    }
    await app(scope, receive, send)
    status = messages[0]["status"] if messages else None
    raw = b"".join(m.get("body", b"") for m in messages[1:])
    return status, raw


def run_request(tiny_model, path, body, disconnect_after=DISCONNECT_AFTER):
    """POST once, then wait for the engine to settle; return (status, body, stats)."""
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    try:
        status, raw = asyncio.run(_post(app, path, body, disconnect_after))
        deadline = time.time() + 5.0
        while engine.stats()["active_requests"] and time.time() < deadline:
            time.sleep(0.02)
        stats = engine.stats()
    finally:
        asyncio.run(engine.shutdown())
    return status, raw, stats


def completion_body():
    return {
        "model": "tiny",
        "prompt": "w3 w4 w5",
        "max_tokens": MAX_TOKENS,
        "temperature": 0.0,
        "ignore_eos": True,
    }


def chat_body():
    return {
        "model": "tiny",
        "messages": [{"role": "user", "content": "w3 w4 w5"}],
        "max_tokens": MAX_TOKENS,
        "temperature": 0.0,
        "ignore_eos": True,
    }


@pytest.mark.usefixtures("slow_steps")
def test_abandoned_completion_stops_generating(tiny_model):
    """A hung-up /v1/completions must not be decoded to max_tokens."""
    status, raw, stats = run_request(tiny_model, "/v1/completions", completion_body())
    assert stats["active_requests"] == 0, "the sequence was not released"
    assert stats["generation_tokens"] < MAX_TOKENS, (
        f"engine generated {stats['generation_tokens']}/{MAX_TOKENS} tokens for a client "
        "that had already disconnected"
    )
    assert status == 499
    assert json.loads(raw)["error"]["code"] == "client_disconnected"


@pytest.mark.usefixtures("slow_steps")
def test_abandoned_chat_completion_stops_generating(tiny_model):
    """Same contract on /v1/chat/completions."""
    status, raw, stats = run_request(tiny_model, "/v1/chat/completions", chat_body())
    assert stats["active_requests"] == 0, "the sequence was not released"
    assert stats["generation_tokens"] < MAX_TOKENS, (
        f"engine generated {stats['generation_tokens']}/{MAX_TOKENS} tokens for a client "
        "that had already disconnected"
    )
    assert status == 499
    assert json.loads(raw)["error"]["code"] == "client_disconnected"


@pytest.mark.usefixtures("slow_steps")
def test_live_client_is_not_cancelled(tiny_model):
    """The watcher must not fire for a client that stays to read its answer."""
    status, _, stats = run_request(
        tiny_model, "/v1/completions", completion_body(), disconnect_after=30.0
    )
    assert status == 200
    assert stats["generation_tokens"] == MAX_TOKENS

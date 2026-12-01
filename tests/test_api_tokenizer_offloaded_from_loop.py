"""Request-path prompt tokenization must not run on the uvicorn event loop.

``tokenizer.encode`` and ``tokenizer.apply_chat_template`` are pure CPU work
proportional to the prompt.  Called inline from an ``async def`` handler they
occupy the single event loop for the whole call: every other request -- a
``/health`` probe, an already-open SSE stream, the *next* client's request --
waits for it.  On this repo's Qwen3-0.6B tokenizer one megabyte of chat prompt
costs ~770 ms (measured with ``direct_cost.py`` in the 035026 lane), and the
block happens *before* the ``max_model_len`` guard, so an oversized body that
is about to be refused as a 400 still freezes the server for seconds.

The witness is a sleeping stub tokenizer: one call is 250 ms, which is long
enough that an inline call dominates the loop and short enough that four of
them stay well inside a test.  A heartbeat coroutine samples the loop every
5 ms; while the tokenizer sleeps off-loop the heartbeat keeps ticking, so the
worst observed gap stays small.  Inline, the worst gap is at least one whole
tokenizer call.

Both directions are pinned:

* the loop stays responsive (``worst gap < 100 ms``), and
* the endpoints keep the contracts they had: ``/v1/completions`` and
  ``/v1/chat/completions`` still answer 200 with the usual body shape, and
  ``/v1/tokenize`` still answers in the request's shape (a one-element batch
  must stay a batch) with the same ``count``.
"""

import asyncio
import time

import httpx
import pytest

from mini_vllm.server.api_server import create_app
from tests.test_api_server import make_engine

pytestmark = pytest.mark.usefixtures("tiny_model")

#: One stub ``encode`` / ``apply_chat_template`` call, in seconds.
STUB_CALL_S = 0.25
#: A worst loop gap below this can only happen when the sleeping call is not on
#: the loop.  Set well under one stub call (250 ms) and well over scheduler
#: jitter under a loaded CI host.
MAX_LOOP_GAP_MS = 100.0

CHAT_TEMPLATE_TEXT = "w3 w4 w5 w6"


class SlowTokenizer:
    """Delegates to a real tokenizer, but every request-path call sleeps.

    The sleep is what makes an inline call visible: it is ``time.sleep`` inside
    a synchronous function, i.e. exactly the shape of the real cost (a blocking
    C call), so it cannot be absorbed by ``await``.
    """

    def __init__(self, inner, call_seconds=STUB_CALL_S):
        self._inner = inner
        self._call_seconds = call_seconds
        self.calls = 0

    def _sleep(self):
        self.calls += 1
        time.sleep(self._call_seconds)

    def encode(self, *args, **kwargs):
        self._sleep()
        return self._inner.encode(*args, **kwargs)

    def apply_chat_template(self, *args, **kwargs):
        self._sleep()
        return CHAT_TEMPLATE_TEXT

    def decode(self, *args, **kwargs):
        return self._inner.decode(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._inner, name)


@pytest.fixture(scope="module")
def app(tiny_model):
    engine = make_engine(tiny_model)
    return create_app(
        engine,
        SlowTokenizer(engine.tokenizer),
        served_model_name="tiny",
        default_max_tokens=4,
    )


async def _measure(app, send):
    """Run ``send`` against ``app`` and return (response, worst loop gap in ms)."""
    gaps = []
    stop = asyncio.Event()

    async def heartbeat():
        while not stop.is_set():
            started = time.perf_counter()
            await asyncio.sleep(0.005)
            gaps.append((time.perf_counter() - started) * 1000.0)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://tiny") as client:
        beat = asyncio.create_task(heartbeat())
        await asyncio.sleep(0.02)
        try:
            response = await send(client)
        finally:
            # Give the heartbeat a moment after the request so a stall that ends
            # exactly at the response boundary is still observed.
            await asyncio.sleep(0.02)
            stop.set()
            await beat
    return response, max(gaps)


def test_chat_completion_measures_prompt_off_the_event_loop(app):
    async def send(client):
        return await client.post(
            "/v1/chat/completions",
            json={
                "model": "tiny",
                "messages": [{"role": "user", "content": "hello"}],
                "max_tokens": 2,
            },
        )

    response, worst_gap = asyncio.run(_measure(app, send))

    assert worst_gap < MAX_LOOP_GAP_MS, (
        f"event loop stalled {worst_gap:.0f} ms while a chat prompt was measured; "
        f"one tokenizer call is {STUB_CALL_S * 1000:.0f} ms, so the call ran on the loop"
    )
    assert response.status_code == 200, response.text
    assert response.json()["choices"][0]["message"]["role"] == "assistant"


def test_completion_prompt_length_measured_off_the_event_loop(app):
    async def send(client):
        return await client.post(
            "/v1/completions",
            json={"model": "tiny", "prompt": "w3 w4 w5 w6", "max_tokens": 2},
        )

    response, worst_gap = asyncio.run(_measure(app, send))

    assert worst_gap < MAX_LOOP_GAP_MS, (
        f"event loop stalled {worst_gap:.0f} ms while a completion prompt was measured; "
        f"one tokenizer call is {STUB_CALL_S * 1000:.0f} ms, so the call ran on the loop"
    )
    assert response.status_code == 200, response.text
    assert response.json()["choices"][0]["text"] is not None


def test_tokenize_batch_runs_off_the_event_loop_and_keeps_its_shape(app):
    batch = ["w3 w4", "w5 w6", "w7 w8", "w9 w10"]

    async def send(client):
        return await client.post("/v1/tokenize", json={"prompt": batch})

    response, worst_gap = asyncio.run(_measure(app, send))

    assert worst_gap < MAX_LOOP_GAP_MS, (
        f"event loop stalled {worst_gap:.0f} ms while a tokenize batch ran; "
        f"{len(batch)} calls of {STUB_CALL_S * 1000:.0f} ms each ran on the loop"
    )
    body = response.json()
    assert response.status_code == 200, body
    # Shape follows the request, not the prompt count.
    assert isinstance(body["tokens"], list) and len(body["tokens"]) == len(batch)
    assert all(isinstance(ids, list) for ids in body["tokens"])
    assert body["count"] == sum(len(ids) for ids in body["tokens"])


def test_one_element_tokenize_batch_stays_a_batch(app):
    async def send(client):
        return await client.post("/v1/tokenize", json={"prompt": ["w3 w4"]})

    response, _ = asyncio.run(_measure(app, send))

    body = response.json()
    assert response.status_code == 200, body
    assert isinstance(body["tokens"], list) and len(body["tokens"]) == 1
    assert isinstance(body["tokens"][0], list)

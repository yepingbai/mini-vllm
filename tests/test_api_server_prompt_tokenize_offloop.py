"""Pin that prompt-length validation never blocks the event loop.

MARKER: prompt-tokenize-offloop-034015

``/v1/completions`` tokenizes every string prompt on the event loop just to
compare its length against ``max_model_len``.  That work is unbounded in the
request body (an 18 MB body is 4.0 M tokens and 16 s of tokenizer CPU), so one
oversized -- and therefore *rejected* -- request freezes ``/health``, ``/metrics``
and every in-flight SSE stream for as long as the encode runs.  A liveness probe
then reports a healthy server as dead.  The count belongs on a worker thread.
"""

import asyncio
import time

import httpx

from mini_vllm.server.api_server import create_app


class _SlowTokenizer:
    """Stands in for the real tokenizer: encode costs wall-clock CPU."""

    def encode(self, text, add_special_tokens=True):
        time.sleep(1.0)
        return list(range(max(len(text) // 4, 1)))

    def decode(self, token_ids, skip_special_tokens=True):
        return "x"


class _Config:
    max_model_len = 4096
    vocab_size = 100


class _FakeEngine:
    config = _Config()
    model_path = "fake"

    def is_fatal(self):
        return False

    def stats(self):
        return {}


def test_event_loop_stays_responsive_while_oversized_prompt_is_validated():
    app = create_app(
        _FakeEngine(), _SlowTokenizer(), served_model_name="fake", shutdown_engine=False
    )

    async def scenario():
        # A heartbeat measures the loop directly: it can only be late if some
        # other request is holding the loop, which is exactly the defect.  (A
        # timed /health probe is racy -- the probe may be served before the
        # blocked request reaches the measurement.)
        gaps = []

        async def heartbeat():
            last = time.perf_counter()
            while True:
                await asyncio.sleep(0.01)
                now = time.perf_counter()
                gaps.append(now - last)
                last = now

        beat = asyncio.create_task(heartbeat())
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            await asyncio.sleep(0.05)
            response = await client.post(
                "/v1/completions", json={"prompt": "x" * 20000, "max_tokens": 1}
            )
        beat.cancel()
        return response, max(gaps)

    response, worst_gap = asyncio.run(scenario())
    # Red before the fix: the loop is stuck inside encode() for 1 s while a
    # request that will be rejected is validated.
    assert worst_gap < 0.5, f"event loop stalled for {worst_gap * 1000:.0f} ms in one prompt encode"
    # The request is still refused, with the engine's own message: moving the
    # measurement off the loop must not change the contract.
    assert response.status_code == 400, response.text
    assert "max_model_len" in response.json()["error"]["message"]

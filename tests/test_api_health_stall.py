"""A liveness probe must probe progress, not just a living thread.

A worker thread blocked inside ``LLMEngine.step`` (hung kernel, stalled mmap,
swapped-out weight page) is alive, so ``is_fatal()``-only health answers 200
forever while every request -- including the ones queued behind it -- waits for
a reply that cannot come.  An orchestrator then never restarts the pod and a
load balancer keeps routing traffic to a server that can serve none of it.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm import AsyncLLMEngine
from mini_vllm.server.api_server import create_app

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


@pytest.fixture()
def app_and_engine(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app, raise_server_exceptions=False) as client:
        try:
            yield client, engine
        finally:
            # The stand-in below exists only to simulate a wedge; drop it before
            # shutdown so the engine does not try to abort a non-request.
            engine._requests.clear()


def test_health_reports_a_stalled_step_loop(app_and_engine):
    client, engine = app_and_engine
    assert client.get("/health").status_code == 200, "idle engine must be healthy"
    # A request is in flight and the loop has completed no step for a long time:
    # the thread is alive, so only a progress probe can see the wedge.
    engine._requests["stuck-request"] = object()
    engine._last_progress -= 3600.0
    body = client.get("/health")
    assert body.status_code == 503, "a wedged engine must not answer healthy"
    payload = body.json()
    assert payload["status"] == "stalled"
    assert payload["no_progress_seconds"] >= 3600.0
    assert payload["threshold_seconds"] > 0


def test_a_resumed_step_loop_makes_health_ok_again(app_and_engine):
    client, engine = app_and_engine
    engine._requests["stuck-request"] = object()
    engine._last_progress -= 3600.0
    assert client.get("/health").status_code == 503
    # The wedge clears and the work is done: the probe must recover by itself.
    del engine._requests["stuck-request"]
    assert engine.is_stalled(10.0) is False
    assert client.get("/health").status_code == 200


def test_an_idle_engine_is_never_stalled(app_and_engine):
    client, engine = app_and_engine
    engine._last_progress -= 3600.0
    assert engine.is_stalled(1.0) is False, "nothing is owed, so nothing is late"
    assert client.get("/health").status_code == 200


def test_metrics_publishes_the_stall_gauges(app_and_engine):
    client, engine = app_and_engine
    text = client.get("/metrics").text
    assert "mini_vllm_engine_no_progress_seconds" in text
    assert "mini_vllm_engine_stalled" in text
    assert "mini_vllm_engine_stalled 0" in text
    engine._requests["stuck-request"] = object()
    engine._last_progress -= 3600.0
    text = client.get("/metrics").text
    assert "mini_vllm_engine_stalled 1" in text

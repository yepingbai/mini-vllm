"""Pin the router-level 404/405 (and any Starlette-raised HTTPException) envelope.

Starlette's router raises ``starlette.exceptions.HTTPException`` -- the base of
``fastapi.HTTPException`` -- from ``not_found`` and ``Route.handle``.  Before
this file existed the app registered its handler only on the FastAPI subclass,
so FastAPI's own ``setdefault`` handler on the base key won and unknown paths /
wrong methods returned ``{"detail": "..."}`` instead of the project-wide
``{"error": {...}}`` envelope.  The ``Allow`` header from ``exc.headers`` must
survive the rewrite; every 405 assertion below checks it.

The three "control" tests at the bottom pass on the unfixed code too -- they
guard against over-broad registration and are deliberately not the witness.
"""

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException as StarletteHTTPException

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
def client(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)

    async def teapot(request: Request):
        raise StarletteHTTPException(418, detail="teapot", headers={"X-Probe": "starlette"})

    app.add_api_route("/probe/starlette-http", teapot, methods=["GET"])
    with TestClient(app) as test_client:
        yield test_client


def assert_envelope(response, status, message):
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"message", "type"}
    assert body["error"]["message"] == message
    assert body["error"]["type"] == "invalid_request_error"


def test_unknown_path_404_uses_the_envelope(client):
    assert_envelope(client.get("/nope"), 404, "Not Found")


def test_multi_segment_unknown_path_404_uses_the_envelope(client):
    assert_envelope(client.get("/v1/models/nope/extra"), 404, "Not Found")


def test_wrong_method_405_uses_the_envelope_and_keeps_allow(client):
    response = client.get("/v1/completions")
    assert_envelope(response, 405, "Method Not Allowed")
    assert response.headers["allow"] == "POST"


def test_options_405_uses_the_envelope_and_keeps_allow(client):
    response = client.options("/health")
    assert_envelope(response, 405, "Method Not Allowed")
    assert response.headers["allow"] == "GET"


def test_head_405_keeps_allow(client):
    response = client.head("/health")
    assert response.status_code == 405
    assert response.headers["allow"] == "GET"


def test_starlette_raised_http_exception_uses_the_envelope_and_keeps_its_headers(client):
    response = client.get("/probe/starlette-http")
    assert_envelope(response, 418, "teapot")
    assert response.headers["x-probe"] == "starlette"


def test_app_level_404_body_is_byte_identical(client):
    """Broadening the handler key must not retype the app's own 404."""

    response = client.get("/v1/models/nope")
    assert response.status_code == 404
    assert response.content == (
        b'{"error":{"message":"model \'nope\' not found","type":"invalid_request_error"}}'
    )


def test_400_bodies_keep_their_own_type(client):
    response = client.post("/v1/completions", json={"prompt": []})
    assert response.status_code == 400
    assert response.json()["error"]["type"] == "invalid_request_error"


def test_success_paths_are_untouched(client):
    assert client.get("/").status_code == 200
    assert client.get("/version").json()["model"] == "tiny"
    assert client.get("/v1/models").json()["data"][0]["id"] == "tiny"

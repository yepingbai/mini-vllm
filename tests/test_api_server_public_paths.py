"""``--api-key`` must gate every route except the health probe.

The middleware used to test ``request.url.path.startswith("/v1")``, which reads
like "the API is protected" but is really "the paths that happen to start with
/v1 are protected".  The server's own metadata doors --
``/``, ``/version``, ``/metrics`` and the framework's ``/docs``, ``/redoc``,
``/openapi.json`` -- answered 200 to an anonymous client, leaking the build, the
model name and the traffic pattern of a server whose operator had explicitly
asked for authentication.

``/health`` is the documented exception: the probe that decides whether to
restart the process cannot carry a bearer token, so gating it would turn a
healthy server into a crash loop.  These tests pin both halves.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm.server.api_server import create_app
from tests.test_api_server import make_engine

pytestmark = pytest.mark.usefixtures("tiny_model")

KEY = "s3cret"
AUTH = {"Authorization": f"Bearer {KEY}"}


def build_app(tiny_model):
    engine = make_engine(tiny_model)
    return create_app(engine, engine.tokenizer, served_model_name="tiny", api_key=KEY)


@pytest.mark.parametrize("path", ["/", "/version", "/metrics", "/openapi.json", "/docs"])
def test_metadata_doors_are_refused_without_a_credential(tiny_model, path):
    app = build_app(tiny_model)
    with TestClient(app) as client:
        response = client.get(path)
        assert response.status_code == 401, f"{path} served {response.status_code} anonymously"
        assert response.json()["error"]["code"] == "invalid_api_key"


@pytest.mark.parametrize("path", ["/", "/version", "/metrics", "/openapi.json"])
def test_metadata_doors_answer_once_authenticated(tiny_model, path):
    """The gate must hide the route, not break it for a legitimate caller."""
    app = build_app(tiny_model)
    with TestClient(app) as client:
        response = client.get(path, headers=AUTH)
        assert response.status_code == 200, f"{path} failed for an authenticated caller"
        assert KEY not in response.text


def test_health_stays_public_because_a_probe_cannot_carry_a_token(tiny_model):
    app = build_app(tiny_model)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        # A wrong credential is not an error on a public route either.
        assert client.get("/health", headers={"Authorization": "Bearer nope"}).status_code == 200


def test_the_v1_routes_are_still_gated_and_none_is_publicly_listed(tiny_model):
    from mini_vllm.server.api_server import PUBLIC_PATHS

    app = build_app(tiny_model)
    with TestClient(app) as client:
        assert client.get("/v1/models").status_code == 401
        assert client.get("/v1/models", headers=AUTH).status_code == 200
    # The allow-list is exactly the health probe: adding a door here is a
    # decision, not an accident.
    assert PUBLIC_PATHS == frozenset({"/health"})

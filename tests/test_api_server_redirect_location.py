"""A trailing-slash 307 must not echo the client's ``Host`` header back at it.

Starlette builds the redirect target with ``URL(scope=redirect_scope)``, and the
scope carries the *request's* host, so ``GET /health/`` with ``Host:
evil.example`` used to answer ``Location: http://evil.example/health``.  Every
route here is registered without a trailing slash, so the only redirects the
server ever emits are these, and all of them used to name the caller's own Host.

The fix rewrites a same-origin absolute ``Location`` into a path-only reference
(RFC 7231 7.1.2 allows it, and HTTP clients resolve it against the request URL),
which keeps the missing-slash convenience working while removing the reflection.
A cross-origin ``Location`` is left alone: it belongs to whoever set it.
"""

import pytest
from fastapi.testclient import TestClient

from tests.test_api_server import make_engine

pytestmark = pytest.mark.usefixtures("tiny_model")

EVIL_HOST = "evil.example:8080"

# Every door the app registers without a trailing slash.
SLASH_DOORS = ["/health", "/version", "/metrics", "/v1/models", "/docs", "/openapi.json"]


def build_app(tiny_model):
    engine = make_engine(tiny_model)
    from mini_vllm.server.api_server import create_app

    return create_app(engine, engine.tokenizer, served_model_name="tiny")


@pytest.fixture()
def client(tiny_model):
    with TestClient(build_app(tiny_model), follow_redirects=False) as test_client:
        yield test_client


@pytest.mark.parametrize("door", SLASH_DOORS)
def test_the_trailing_slash_redirect_is_path_relative(client, door):
    response = client.get(f"{door}/")
    assert response.status_code == 307, f"{door}/ answered {response.status_code} instead of redirecting"
    location = response.headers["location"]
    assert location.startswith("/"), f"{door}/ redirected to the absolute {location!r}"
    assert "://" not in location, f"{door}/ redirected to the absolute {location!r}"
    assert location == door


@pytest.mark.parametrize("door", SLASH_DOORS)
def test_the_redirect_never_echoes_the_clients_host_header(client, door):
    response = client.get(f"{door}/", headers={"Host": EVIL_HOST})
    assert response.status_code == 307
    location = response.headers["location"]
    assert "evil.example" not in location, f"{door}/ reflected the Host header: {location!r}"
    assert location == door


def test_the_query_string_survives_the_redirect(client):
    """Rewriting the origin must not drop the part the caller actually sent."""
    response = client.get("/health/?x=1&y=two")
    assert response.status_code == 307
    assert response.headers["location"] == "/health?x=1&y=two"


def test_a_percent_encoded_path_survives_the_redirect(client):
    response = client.get("/v1/models/a%20b/")
    assert response.status_code == 307
    location = response.headers["location"]
    assert location.startswith("/"), location
    assert "a%20b" in location, location


def test_the_missing_slash_convenience_still_works(client):
    """The 307 must remain followable: a client that retries still gets 200."""
    redirect = client.get("/health/")
    assert redirect.status_code == 307
    assert client.get(redirect.headers["location"]).status_code == 200


def test_an_ordinary_response_gains_no_location_header(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert "location" not in response.headers, "the middleware invented a Location header"


def test_the_redirect_keeps_its_status_and_other_headers(client):
    response = client.get("/health/", headers={"Host": EVIL_HOST})
    assert response.status_code == 307
    # Only the Location value may change; the redirect itself is untouched.
    assert set(response.headers) >= {"content-length", "location"}

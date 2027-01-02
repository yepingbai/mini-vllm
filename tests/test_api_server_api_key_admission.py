"""``create_app`` must admit the ``api_key`` it is handed.

``_authorize`` treats a falsy key as "authentication is off" and compares the
client credential after ``.strip()``.  Both halves mean a key the operator did
supply can still be unable to do its job:

* ``mini-vllm serve --api-key "$MINI_VLLM_API_KEY"`` with the variable unset
  forwards ``""``, which is falsy -- the server listens and serves every
  ``/v1`` route with no credential at all, and exits 0, so nothing downstream
  can notice.
* A key with surrounding whitespace compares against a *trimmed* client value,
  so no client can ever send it: every request 401s forever.

The app factory therefore refuses such a key at construction, where a human
can read the reason.  These tests pin the refusal and the behaviour it must
not disturb: ``None`` still means open, and a well-formed key still enforces.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm.server.api_server import create_app
from tests.test_api_server import make_engine

pytestmark = pytest.mark.usefixtures("tiny_model")


def build_app(tiny_model, api_key):
    engine = make_engine(tiny_model)
    return create_app(engine, engine.tokenizer, served_model_name="tiny", api_key=api_key)


def test_empty_api_key_is_refused_at_construction(tiny_model):
    # The unset-variable case: "" must never be read as "no authentication".
    with pytest.raises(ValueError) as excinfo:
        build_app(tiny_model, "")
    message = str(excinfo.value)
    assert "api_key" in message
    assert "None" in message


def test_whitespace_only_api_key_is_refused_at_construction(tiny_model):
    with pytest.raises(ValueError) as excinfo:
        build_app(tiny_model, "   ")
    assert "api_key" in str(excinfo.value)


@pytest.mark.parametrize("padded", ["  s3cret", "s3cret  ", "\ts3cret", "s3cret\n"])
def test_padded_api_key_is_refused_at_construction(tiny_model, padded):
    # A padded key is unreachable: _authorize trims the client credential, so
    # this server could only ever answer 401.  Fail at startup instead.
    with pytest.raises(ValueError) as excinfo:
        build_app(tiny_model, padded)
    assert "whitespace" in str(excinfo.value)


def test_a_well_formed_api_key_is_still_accepted(tiny_model):
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", api_key="s3cret")
    with TestClient(app) as client:
        assert client.get("/v1/models").status_code == 401
        ok = client.get("/v1/models", headers={"Authorization": "Bearer s3cret"})
        assert ok.status_code == 200


def test_no_api_key_still_means_authentication_is_off(tiny_model):
    # The documented way to disable auth is None, and it must keep working.
    engine = make_engine(tiny_model)
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", api_key=None)
    with TestClient(app) as client:
        assert client.get("/v1/models").status_code == 200
        completion = client.post(
            "/v1/completions", json={"prompt": "hi", "max_tokens": 2}
        )
        assert completion.status_code == 200


def test_an_unset_environment_variable_is_refused_not_fail_open(tiny_model, monkeypatch):
    # What the operator actually does: read the key from the environment.
    monkeypatch.delenv("MINI_VLLM_API_KEY", raising=False)
    with pytest.raises(ValueError):
        build_app(tiny_model, __import__("os").environ.get("MINI_VLLM_API_KEY", ""))

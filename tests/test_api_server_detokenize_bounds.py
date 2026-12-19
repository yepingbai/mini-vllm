"""``/v1/detokenize`` must answer a bad token id with the 4xx envelope.

``tokenizer.decode`` is not a validator. A negative id (``-1``) or one above
``2**32-1`` makes the C tokenizer raise ``OverflowError``; that is not a
``ValueError``, so the generic handler turns a plain client typo into a typed
but wrong ``500 server_error``. ``/v1/completions`` already rejects the very
same ids with ``400 invalid_request_error`` (``prompt token id ... is outside
the model vocabulary``), so the two endpoints disagree about whose fault an
out-of-vocabulary id is.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm import AsyncLLMEngine
from mini_vllm.server.api_server import create_app

pytestmark = pytest.mark.usefixtures("tiny_model")


@pytest.fixture()
def engine(tiny_model):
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
def client(engine):
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=8)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.mark.parametrize("bad_id", [-1, 2**32, 9999])
def test_out_of_vocabulary_id_is_a_typed_client_error(client, bad_id):
    response = client.post("/v1/detokenize", json={"tokens": [bad_id]})
    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["type"] == "invalid_request_error"
    assert error["message"] == (
        f"token id {bad_id} is outside the model vocabulary [0, 128)"
    )


def test_completions_agrees_with_detokenize_on_the_same_id(client):
    detok = client.post("/v1/detokenize", json={"tokens": [-1]})
    cmpl = client.post("/v1/completions", json={"prompt": [-1], "max_tokens": 1})
    assert detok.status_code == cmpl.status_code == 400
    assert detok.json()["error"]["type"] == cmpl.json()["error"]["type"]


def test_valid_ids_and_the_empty_list_still_decode(client, tokenizer):
    expected = tokenizer.decode([3, 4], skip_special_tokens=True)
    response = client.post("/v1/detokenize", json={"tokens": [3, 4]})
    assert response.status_code == 200
    assert response.json() == {"text": expected}

    empty = client.post("/v1/detokenize", json={"tokens": []})
    assert empty.status_code == 200
    assert empty.json() == {"text": ""}

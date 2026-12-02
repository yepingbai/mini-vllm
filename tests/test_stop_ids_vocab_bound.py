"""RED-FIRST test for `samp-vocab-bound-stop-token-ids` (base 188e343).

Written to be dropped into ``tests/`` verbatim, kept out of the repo for this
read-only lane and run with the repo on ``sys.path``.

The defect: ``SamplingParams.__post_init__`` builds the stop-id list with
``[int(t) for t in ...]`` (mini_vllm/sampling_params.py:151).  ``int()`` does not
fail on the wrong element, it rewrites it onto a *different* token
(``151645.9 -> 151645``, ``True -> 1`` = ``<eos>``, ``"42" -> [4, 2]``), and it
passes ``-5`` / ``151936`` through untouched.  Nothing downstream can see the
rewrite: ``Scheduler._finish_reason`` only compares equality against generated
tokens, ``prepare_bans`` filters out-of-range ids out, and the request therefore
answers 200 and runs to ``max_tokens`` with ``finish_reason="length"`` -- a
silently dropped stop condition.

Three doors must refuse the same class of input:
  * construction (``SamplingParams`` direct: library, CLI, ``LLM``) -- the
    vocabulary-free part (type / sign) belongs here;
  * engine admission (``LLMEngine.add_request``: no pydantic schema is involved)
    -- the ``[0, vocab_size)`` part, exactly like the prompt-id guard above it;
  * HTTP (``/v1/completions`` + ``/v1/chat/completions``) as the shaped 400,
    before a streaming status line is committed.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm import AsyncLLMEngine
from mini_vllm.engine.llm_engine import LLMEngine
from mini_vllm.sampling_params import SamplingParams
from mini_vllm.server.api_server import create_app
from tests.tiny_model import build_tiny_model, build_tokenizer

VOCAB_SIZE = 128  # tests/tiny_model.py TINY_CONFIG["vocab_size"]
OOV = VOCAB_SIZE  # schema-legal int, one past the embedding table
ENGINE_KWARGS = dict(
    device="cpu",
    dtype="float32",
    max_model_len=128,
    max_num_seqs=4,
    max_num_batched_tokens=128,
    kvcache_block_size=4,
    num_kvcache_blocks=64,
    enforce_eager=True,
)


@pytest.fixture(scope="module")
def model_dir(tmp_path_factory):
    path = tmp_path_factory.mktemp("stop-ids-tiny")
    build_tiny_model(str(path))
    build_tokenizer(str(path))
    return str(path)


@pytest.fixture(scope="module")
def engine(model_dir):
    return LLMEngine(model_dir, **ENGINE_KWARGS)


@pytest.fixture(scope="module")
def async_engine(model_dir):
    return AsyncLLMEngine(model_dir, **ENGINE_KWARGS)


@pytest.fixture(scope="module")
def client(async_engine):
    app = create_app(
        async_engine,
        async_engine.tokenizer,
        served_model_name="tiny",
        default_max_tokens=4,
    )
    # raise_server_exceptions=False is what a real client sees.
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


# --------------------------------------------------------------- construction


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(151645.9, id="fractional-float"),
        pytest.param(3.0, id="integral-float"),
        pytest.param(True, id="bool-true"),
        pytest.param(False, id="bool-false"),
        pytest.param("7", id="numeric-string"),
        pytest.param(b"3", id="bytes"),
        pytest.param(-1, id="negative"),
        pytest.param(-5, id="negative-large"),
    ],
)
def test_construction_refuses_non_token_ids(bad):
    with pytest.raises(ValueError, match=r"stop_token_ids\[0\]"):
        SamplingParams(stop_token_ids=[bad])


def test_construction_refuses_a_bare_string_that_iterates_into_ids():
    """``stop_token_ids="42"`` used to become ``[4, 2]`` -- two other tokens."""
    with pytest.raises(ValueError, match=r"stop_token_ids\[0\]"):
        SamplingParams(stop_token_ids="42")


def test_construction_names_the_offending_index():
    with pytest.raises(ValueError, match=r"stop_token_ids\[1\]"):
        SamplingParams(stop_token_ids=[7, 2.9])


def test_valid_ids_are_preserved_exactly():
    ids = [7, 8, 42, VOCAB_SIZE - 1]
    assert SamplingParams(stop_token_ids=ids).stop_token_ids == ids
    assert all(type(token_id) is int for token_id in SamplingParams(stop_token_ids=ids).stop_token_ids)


def test_no_stop_ids_is_still_free():
    for kwargs in ({}, {"stop_token_ids": None}, {"stop_token_ids": []}):
        assert SamplingParams(**kwargs).stop_token_ids == []


# ------------------------------------------------------------ engine admission


def test_engine_refuses_out_of_vocabulary_stop_id(engine):
    """Same door, same guard as the prompt id two lines above it."""
    with pytest.raises(ValueError, match=r"stop_token_ids"):
        engine.add_request([3, 4, 5], SamplingParams(stop_token_ids=[OOV], max_tokens=2))


def test_engine_refuses_negative_stop_id(engine):
    with pytest.raises(ValueError, match=r"stop_token_ids"):
        engine.add_request([3, 4, 5], SamplingParams(stop_token_ids=[-1], max_tokens=2))


def test_engine_still_accepts_an_in_vocabulary_stop_id(engine):
    seq = engine.add_request([3, 4, 5], SamplingParams(stop_token_ids=[42], max_tokens=2))
    assert seq.sampling_params.stop_token_ids == [42]
    engine.abort_request(seq.seq_id)


def test_engine_rejection_leaves_the_engine_healthy(engine):
    before = engine.stats()["running"]
    with pytest.raises(ValueError):
        engine.add_request([3, 4, 5], SamplingParams(stop_token_ids=[OOV], max_tokens=2))
    assert engine.stats()["running"] == before


# ------------------------------------------------------------------- HTTP edge


def test_http_refuses_out_of_vocabulary_stop_id(client):
    response = client.post(
        "/v1/completions",
        json={"prompt": [3, 4, 5], "max_tokens": 4, "temperature": 0, "stop_token_ids": [OOV]},
    )
    assert response.status_code == 400, response.text
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["type"] == "invalid_request_error"
    assert "stop_token_ids" in body["error"]["message"]
    assert str(OOV) in body["error"]["message"]


def test_http_refuses_negative_stop_id(client):
    response = client.post(
        "/v1/completions",
        json={"prompt": [3, 4, 5], "max_tokens": 4, "temperature": 0, "stop_token_ids": [-5]},
    )
    assert response.status_code == 400, response.text
    assert response.json()["error"]["type"] == "invalid_request_error"


def test_http_refuses_oov_stop_id_before_sse_starts(client):
    response = client.post(
        "/v1/completions",
        json={
            "prompt": [3, 4, 5],
            "max_tokens": 4,
            "temperature": 0,
            "stream": True,
            "stop_token_ids": [OOV],
        },
    )
    assert response.status_code == 400, response.text
    assert not response.headers["content-type"].startswith("text/event-stream")


def test_http_chat_door_refuses_oov_stop_id(client):
    response = client.post(
        "/v1/chat/completions",
        json={
            "messages": [{"role": "user", "content": "w1 w2"}],
            "max_tokens": 2,
            "temperature": 0,
            "stop_token_ids": [OOV],
        },
    )
    assert response.status_code == 400, response.text
    assert response.json()["error"]["type"] == "invalid_request_error"


def test_http_refuses_when_the_vocabulary_bound_is_unknown(client, monkeypatch):
    """No bound means no check, so the request must fail closed -- 500, as the
    prompt path already does, not a 200 that silently ignores the stop id."""
    monkeypatch.setattr(
        "mini_vllm.server.api_server._model_vocab_size", lambda engine: None
    )
    # A *string* prompt, so only the stop-id path needs the bound (a token-list
    # prompt would already fail closed through the prompt-id guard).
    response = client.post(
        "/v1/completions",
        json={"prompt": "w3 w4", "max_tokens": 4, "temperature": 0, "stop_token_ids": [42]},
    )
    assert response.status_code == 500, response.text
    assert response.json()["error"]["type"] == "server_error"


# ----------------------------------------------------- green behaviour controls


def test_http_green_control_in_vocabulary_stop_id_still_stops(client):
    """A real id must keep ending the request early, byte-identically."""
    payload = {"prompt": [3, 4, 5], "max_tokens": 4, "temperature": 0, "ignore_eos": True}
    plain = client.post("/v1/completions", json=payload)
    assert plain.status_code == 200, plain.text
    assert plain.json()["choices"][0]["finish_reason"] == "length"

    tokens = plain.json()["choices"][0]["text"]
    assert tokens  # greedy text is stable for this tiny model
    first_id = client.post(
        "/v1/tokenize", json={"prompt": tokens.split()[0], "add_special_tokens": False}
    ).json()["tokens"][0]
    stopped = client.post("/v1/completions", json={**payload, "stop_token_ids": [first_id]})
    assert stopped.status_code == 200, stopped.text
    assert stopped.json()["choices"][0]["finish_reason"] == "stop"


def test_http_green_control_no_stop_ids_is_unaffected(client):
    response = client.post(
        "/v1/completions",
        json={"prompt": [3, 4, 5], "max_tokens": 3, "temperature": 0, "ignore_eos": True},
    )
    assert response.status_code == 200, response.text

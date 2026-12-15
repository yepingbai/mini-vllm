"""An explicit ``max_tokens`` the context window cannot hold must be a 400.

The engine clamps the output budget to the remaining context
(``mini_vllm/engine/scheduler.py:236``:
``length_limit = min(params.max_tokens, max_model_len - num_prompt_tokens)``)
and then reports ``finish_reason="length"``, which is exactly what an honoured
request that happened to run out of room reports.  So a client that asks for
1000 tokens against a 100-token prompt on a 128-token model receives ``200``,
28 tokens and ``"length"`` -- byte-identical to the answer for
``max_tokens=28``.  The client cannot tell that its budget was rewritten.

The prompt-length guard already refuses a prompt that does not fit
(``prompt has N tokens, max_model_len is M``); this is the same arithmetic one
term later, and it is refused with the same 400 shape.

A budget the client did **not** name is deliberately still clamped, not
refused: ``default_max_tokens`` is the server's own soft ceiling and is
frequently larger than the remaining context (the gate's own configuration
uses a long default against a short window), so refusing the default
configuration would turn a normal request into a 400.  Only an *explicitly
requested* budget that cannot fit is a client mistake.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm import AsyncLLMEngine
from mini_vllm.server.api_server import _apply_chat_template, create_app
from mini_vllm.server.protocol import ChatMessage

pytestmark = pytest.mark.usefixtures("tiny_model")

MAX_MODEL_LEN = 128
DEFAULT_MAX_TOKENS = 8


@pytest.fixture()
def engine(tiny_model):
    return AsyncLLMEngine(
        tiny_model,
        device="cpu",
        dtype="float32",
        max_model_len=MAX_MODEL_LEN,
        max_num_seqs=4,
        max_num_batched_tokens=MAX_MODEL_LEN,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )


@pytest.fixture()
def client(engine):
    app = create_app(
        engine,
        engine.tokenizer,
        served_model_name="tiny",
        default_max_tokens=DEFAULT_MAX_TOKENS,
    )
    with TestClient(app) as test_client:
        yield test_client


def long_prompt(engine) -> tuple[str, int]:
    """A prompt that leaves less than 64 tokens of context, and its real length."""
    text = " ".join(f"w{i}" for i in range(100))
    length = len(engine.tokenizer.encode(text))
    assert length < MAX_MODEL_LEN, "the prompt itself must still fit"
    return text, length


def refuse_message(budget: int, length: int) -> str:
    return (
        f"max_tokens {budget} with a {length}-token prompt needs "
        f"{length + budget} tokens, max_model_len is {MAX_MODEL_LEN}"
    )


@pytest.mark.parametrize("budget", [29, 64, 1000])
def test_completion_budget_that_cannot_fit_is_refused(client, engine, budget):
    prompt, length = long_prompt(engine)
    response = client.post(
        "/v1/completions",
        json={"prompt": prompt, "max_tokens": budget, "temperature": 0},
    )
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["type"] == "invalid_request_error"
    assert body["error"]["message"] == refuse_message(budget, length)


def test_the_largest_fitting_budget_is_still_served(client, engine):
    prompt, length = long_prompt(engine)
    budget = MAX_MODEL_LEN - length
    response = client.post(
        "/v1/completions",
        json={"prompt": prompt, "max_tokens": budget, "temperature": 0},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["usage"]["completion_tokens"] == budget
    assert body["choices"][0]["finish_reason"] == "length"


def test_an_unnamed_budget_is_clamped_rather_than_refused(client, engine):
    """The server default is a soft ceiling: it must keep working, not 400."""
    prompt, length = long_prompt(engine)
    assert DEFAULT_MAX_TOKENS < MAX_MODEL_LEN - length, "the default must fit here"
    response = client.post("/v1/completions", json={"prompt": prompt, "temperature": 0})
    assert response.status_code == 200
    assert response.json()["usage"]["completion_tokens"] == DEFAULT_MAX_TOKENS


def test_chat_budget_that_cannot_fit_is_refused(client, engine):
    prompt, _ = long_prompt(engine)
    # Tokenise the prompt exactly as the route does (including the plain
    # transcript fallback for a tokenizer without ``chat_template``).
    transcript = _apply_chat_template(
        engine.tokenizer, [ChatMessage(role="user", content=prompt)]
    )
    prompt_ids = engine.tokenizer.encode(transcript, add_special_tokens=False)
    response = client.post(
        "/v1/chat/completions",
        json={
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 64,
            "temperature": 0,
        },
    )
    assert response.status_code == 400
    assert response.json()["error"]["message"] == refuse_message(64, len(prompt_ids))


def test_a_batch_with_one_unfittable_budget_is_refused(client, engine):
    """The check is per prompt: a short sibling must not license a long one."""
    prompt, length = long_prompt(engine)
    response = client.post(
        "/v1/completions",
        json={"prompt": ["w3 w4", prompt], "max_tokens": 64, "temperature": 0},
    )
    assert response.status_code == 400
    assert response.json()["error"]["message"] == refuse_message(64, length)


def test_a_streaming_request_is_refused_before_the_stream_opens(client, engine):
    """A refusal must be a status line, not an SSE error after ``200 OK``."""
    prompt, length = long_prompt(engine)
    response = client.post(
        "/v1/completions",
        json={"prompt": prompt, "max_tokens": 1000, "temperature": 0, "stream": True},
    )
    assert response.status_code == 400
    assert response.json()["error"]["message"] == refuse_message(1000, length)

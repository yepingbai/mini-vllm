"""A chat template that raises must not be downgraded to a 200 with a transcript.

``_apply_chat_template`` carried the comment "Tokenizers without a chat template
get a plain transcript instead", but it never looked at ``tokenizer.chat_template``:
every exception from ``apply_chat_template`` fell through the same ``pass``.  A
template that rejects a role, needs tools, or raises for any other reason
therefore served a 200 whose prompt was ``role: content`` lines with no BOS/EOS
and no generation marker -- the instruct checkpoint answered something the
caller never asked, and the only evidence was the (wrong) completion, because
``finish_reason`` still said ``stop``/``length``.

The fallback is legal only when there is no template.  When a template exists
and raises, the failure is the server's, so it must surface: the stream and
non-stream paths both raise before ``StreamingResponse`` is constructed, so the
existing generic handler turns it into the typed ``{"error": ...}`` 500.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm import AsyncLLMEngine
from mini_vllm.server.api_server import _apply_chat_template, create_app
from mini_vllm.server.protocol import ChatMessage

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


class StubTokenizer:
    """Delegates to the real tokenizer but owns ``chat_template`` and its failures."""

    def __init__(self, inner, *, template="stub-template", error=None, reject_unknown=False):
        self._inner = inner
        self.chat_template = template
        self._error = error
        self._reject_unknown = reject_unknown
        self.calls: list[dict] = []

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True, **kwargs):
        self.calls.append(dict(kwargs))
        if kwargs and self._reject_unknown:
            raise TypeError("apply_chat_template() got an unexpected keyword argument")
        if self._error is not None:
            raise self._error
        return "ask: " + messages[-1]["content"] + "\nanswer: "


def _messages():
    return [ChatMessage(role="user", content="w3 w4")]


def test_a_raising_template_is_not_downgraded_to_a_transcript():
    tokenizer = StubTokenizer(None, error=RuntimeError("template exploded"))

    with pytest.raises(RuntimeError, match="template exploded"):
        _apply_chat_template(tokenizer, _messages())


def test_a_typeerror_without_kwargs_is_a_template_failure_too():
    # The kwargs retry is for templates that reject *unknown keywords*.  When no
    # kwargs were supplied there is nothing to retry: the TypeError is the
    # template failing, and it must not become a transcript either.
    tokenizer = StubTokenizer(None, error=TypeError("bad signature"))

    with pytest.raises(TypeError, match="bad signature"):
        _apply_chat_template(tokenizer, _messages())


def test_a_template_that_rejects_kwargs_is_retried_without_them():
    tokenizer = StubTokenizer(None, reject_unknown=True)

    rendered = _apply_chat_template(tokenizer, _messages(), {"enable_thinking": False})

    assert rendered == "ask: w3 w4\nanswer: "
    assert tokenizer.calls == [{"enable_thinking": False}, {}]


def test_a_failed_kwargs_retry_propagates():
    class BothFail(StubTokenizer):
        def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True, **kwargs):
            self.calls.append(dict(kwargs))
            raise TypeError("still failing")

    tokenizer = BothFail(None)

    with pytest.raises(TypeError, match="still failing"):
        _apply_chat_template(tokenizer, _messages(), {"enable_thinking": False})


def test_no_template_still_gets_the_plain_transcript():
    # What a real HF tokenizer does without a template: apply_chat_template
    # itself raises.  That is the one case the transcript is for.
    tokenizer = StubTokenizer(None, template=None, error=ValueError("chat template is not defined"))

    rendered = _apply_chat_template(tokenizer, _messages())

    assert rendered == "user: w3 w4\nassistant: "
    assert tokenizer.calls == [{}]


def _client(engine, tokenizer, **kwargs):
    app = create_app(engine, tokenizer, served_model_name="tiny", default_max_tokens=2)
    # raise_server_exceptions=False is what a real HTTP client sees.
    return TestClient(app, raise_server_exceptions=False, **kwargs)


def test_chat_request_with_a_raising_template_answers_500(tiny_model):
    engine = make_engine(tiny_model)
    tokenizer = StubTokenizer(engine.tokenizer, error=RuntimeError("template exploded"))
    with _client(engine, tokenizer) as client:
        response = client.post(
            "/v1/chat/completions",
            json={"messages": [{"role": "user", "content": "w3 w4"}], "max_tokens": 2, "temperature": 0},
        )

    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["type"] == "server_error"
    assert "template exploded" not in response.text


def test_streaming_chat_request_with_a_raising_template_answers_500(tiny_model):
    engine = make_engine(tiny_model)
    tokenizer = StubTokenizer(engine.tokenizer, error=RuntimeError("template exploded"))
    with _client(engine, tokenizer) as client:
        response = client.post(
            "/v1/chat/completions",
            json={
                "messages": [{"role": "user", "content": "w3 w4"}],
                "max_tokens": 2,
                "temperature": 0,
                "stream": True,
            },
        )

    # The raise happens while the transcript is built, which is before
    # StreamingResponse exists: a 200 text/event-stream here would mean the
    # client got a status line that already promised a completion.
    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["error"]["type"] == "server_error"


def test_chat_request_with_a_template_and_kwargs_still_answers_200(tiny_model):
    engine = make_engine(tiny_model)
    tokenizer = StubTokenizer(engine.tokenizer, reject_unknown=True)
    with _client(engine, tokenizer) as client:
        response = client.post(
            "/v1/chat/completions",
            json={
                "messages": [{"role": "user", "content": "w3 w4"}],
                "max_tokens": 2,
                "temperature": 0,
                "chat_template_kwargs": {"enable_thinking": False},
            },
        )

    assert response.status_code == 200
    assert tokenizer.calls == [{"enable_thinking": False}, {}]

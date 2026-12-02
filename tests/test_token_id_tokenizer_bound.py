"""A token id the tokenizer cannot name must be refused, not silently decoded.

``config.vocab_size`` is the embedding table's row count; it is not the set of
ids the tokenizer can name.  Qwen3-0.6B is the real case: ``config.json`` says
``vocab_size=151936`` (151936 embedding rows) while the tokenizer names 151669
tokens (151643 base + 26 added), so 267 ids in ``[151669, 151936)`` embed
happily -- ``convert_ids_to_tokens(151700)`` is ``None`` -- and ``decode``
returns ``''``.  Nothing in the request path compared the two, so a client that
sent such an id in a ``list[int]`` prompt got a 200 with an empty completion and
no error at all.

These cases shrink that geometry onto the tiny model: 128 table rows, a
tokenizer that names only the first 100, and the ids 100..127 standing in for
the dead tail.  The guard belongs where the table bound already lives (the
engine's ``add_request`` and the HTTP layer's pre-engine check), because the
smaller of the two bounds is only known once the tokenizer has been loaded.
"""

import pytest
from fastapi.testclient import TestClient

from mini_vllm import AsyncLLMEngine, LLM
from mini_vllm.config import token_id_upper_bound
from mini_vllm.server.api_server import create_app

VOCAB_SIZE = 128  # tests/tiny_model.py TINY_CONFIG["vocab_size"]
NAMED = 100  # ids 100..127 exist as rows but have no token


class ShortTokenizer:
    """A real tokenizer wrapper that names only ``limit`` tokens."""

    def __init__(self, inner, limit):
        self._inner = inner
        self._limit = limit

    def __len__(self):
        return self._limit

    def __getattr__(self, name):
        return getattr(self._inner, name)


class UnsizedTokenizer:
    """``len()`` raises, as it does for tokenizers that predate ``__len__``."""

    def __len__(self):
        raise TypeError("this tokenizer cannot be sized")


# --------------------------------------------------------------------------- #
# T1 -- the bound itself is the smaller of the two counts
# --------------------------------------------------------------------------- #
def test_the_bound_is_the_smaller_of_the_table_and_the_tokenizer():
    tokenizer = ShortTokenizer(object(), NAMED)
    assert token_id_upper_bound(VOCAB_SIZE, tokenizer) == NAMED
    # A tokenizer wider than the table (the usual pretrained case) cannot widen
    # the bound: the table is still the hard edge.
    assert token_id_upper_bound(VOCAB_SIZE, ShortTokenizer(object(), 4096)) == VOCAB_SIZE
    assert token_id_upper_bound(VOCAB_SIZE, ShortTokenizer(object(), VOCAB_SIZE)) == VOCAB_SIZE


def test_a_tokenizer_without_a_usable_length_leaves_the_table_bound():
    # No tokenizer, an unsized one and an empty one all keep the old behaviour,
    # so this change can only narrow the accepted set -- never widen it.
    assert token_id_upper_bound(VOCAB_SIZE, None) == VOCAB_SIZE
    assert token_id_upper_bound(VOCAB_SIZE, UnsizedTokenizer()) == VOCAB_SIZE
    assert token_id_upper_bound(VOCAB_SIZE, ShortTokenizer(object(), 0)) == VOCAB_SIZE


# --------------------------------------------------------------------------- #
# T2 -- the engine refuses an unnamed id at admission
# --------------------------------------------------------------------------- #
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


def build_llm(tiny_model):
    return LLM(tiny_model, **ENGINE_KWARGS)


def test_an_unnamed_id_is_refused_at_admission(tiny_model):
    """Red on the unpatched tree: the id is admitted and decodes to nothing."""
    llm = build_llm(tiny_model)
    try:
        llm.tokenizer = ShortTokenizer(llm.tokenizer, NAMED)
        with pytest.raises(ValueError, match=r"token id 100 is outside the model vocabulary \[0, 100\)"):
            llm.add_request([NAMED])
    finally:
        llm.exit()


def test_a_named_id_at_the_edge_is_still_admitted(tiny_model):
    """Negative control: the last nameable id must keep passing."""
    llm = build_llm(tiny_model)
    try:
        llm.tokenizer = ShortTokenizer(llm.tokenizer, NAMED)
        seq = llm.add_request([NAMED - 1])
        assert seq.token_ids == [NAMED - 1]
    finally:
        llm.exit()


# --------------------------------------------------------------------------- #
# T3 -- the HTTP layer uses the same bound before the engine sees the prompt
# --------------------------------------------------------------------------- #
def test_the_http_layer_uses_the_tokenizer_bound(tiny_model):
    """Red on the unpatched tree: 200 with an empty completion instead of 400."""
    engine = AsyncLLMEngine(tiny_model, **ENGINE_KWARGS)
    # ``shutdown_engine`` defaults to True, so the client's lifespan exit stops
    # the engine thread; calling ``shutdown()`` here would leak a coroutine.
    app = create_app(engine, engine.tokenizer, served_model_name="tiny", default_max_tokens=4)
    engine.engine.tokenizer = ShortTokenizer(engine.engine.tokenizer, NAMED)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post("/v1/completions", json={"prompt": [[NAMED]], "max_tokens": 2})
        assert response.status_code == 400, response.text
        detail = response.json()["error"]["message"]
        assert detail == (
            f"prompt token id {NAMED} is outside the model vocabulary [0, {NAMED})"
        )
        # Negative control: the edge id still reaches the engine.
        ok = client.post("/v1/completions", json={"prompt": [[NAMED - 1]], "max_tokens": 2})
        assert ok.status_code == 200, ok.text

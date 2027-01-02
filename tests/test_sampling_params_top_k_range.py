"""A schema-legal ``top_k`` must not reach the sampler as an int32 overflow.

``CompletionRequest.top_k`` is a bare ``int`` (no upper bound, exactly like
vLLM's, where any value above the vocabulary means "disabled") and
``SamplingParams`` only rejected ``top_k < -1``.  ``ModelRunner.prepare_sample``
then materialises the column as ``torch.int32``; ``torch.tensor`` raises
``value cannot be converted to type int32 without overflow`` for anything above
``2**31 - 1``.  That raise happens inside ``ModelRunner.run`` *after*
``Scheduler.schedule`` allocated the step's KV blocks, so the sequence stays in
``Scheduler.running`` with its blocks charged and every later step re-raises on
the same row -- including steps that belong to other, healthy requests.  The
engine never recovers without a restart.

These tests pin the contract: a ``top_k`` the per-row tensor cannot represent is
refused at the door (``SamplingParams`` / HTTP 400), before any Sequence or
block exists, and an unchanged engine's healthy output is bit-identical.
"""

import tempfile

import pytest
import torch

from mini_vllm import LLM, SamplingParams
from mini_vllm.server.api_server import _build_sampling_params
from mini_vllm.server.protocol import CompletionRequest
from tests.tiny_model import build_tiny_model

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

# Measured on the unpatched base sha e921f6c for this exact prompt/params.
GREEDY_TOKENS = [5, 93, 100]
# SEEDED_TOKENS was [123] * 5 before 112435: that literal recorded the
# per-step re-seeding collapse (constant seed -> same draw every step), not
# healthy sampling.  Re-recorded on the patched tree.
SEEDED_TOKENS = [123, 88, 104, 100, 110]


@pytest.fixture(scope="module")
def model_path():
    with tempfile.TemporaryDirectory() as d:
        build_tiny_model(d)
        yield d


def _engine(model_path):
    return LLM(model_path, **ENGINE_KWARGS)


# --------------------------------------------------------------------------- #
# Parameter contract
# --------------------------------------------------------------------------- #
def test_top_k_above_int32_is_refused():
    with pytest.raises(ValueError, match="int32"):
        SamplingParams(top_k=2**31)
    with pytest.raises(ValueError, match="int32"):
        SamplingParams(top_k=10**18)


def test_int32_max_top_k_is_still_accepted():
    # The boundary is about representability, not about the vocabulary: the
    # largest int32 value is a legal "disabled" spelling and must keep working.
    assert SamplingParams(top_k=2**31 - 1).top_k == 2**31 - 1
    assert SamplingParams(top_k=0).top_k == -1
    assert SamplingParams(top_k=-1).top_k == -1


def test_http_schema_value_is_refused_by_the_params_builder():
    # The HTTP schema admits the value (top_k has no upper bound) and the
    # builder is what turns it into a 400 before any Sequence exists.
    body = CompletionRequest.model_validate({"prompt": "w1 w2 w3", "top_k": 2**31})
    assert body.top_k == 2**31
    with pytest.raises(ValueError, match="int32"):
        _build_sampling_params(body, default_max_tokens=8, stop=None, stop_token_ids=None)
    ok = CompletionRequest.model_validate({"prompt": "w1 w2 w3", "top_k": 2000000})
    params = _build_sampling_params(ok, default_max_tokens=8, stop=None, stop_token_ids=None)
    assert params.top_k == 2000000


# --------------------------------------------------------------------------- #
# Engine-level: the refusal must cost nothing
# --------------------------------------------------------------------------- #
def test_huge_top_k_cannot_brick_the_engine(model_path):
    eng = _engine(model_path)
    before = eng.scheduler.stats()["num_free_kvcache_blocks"]

    # Unpatched this raises RuntimeError from inside the step, leaves the
    # sequence RUNNING with a block charged, and kills every later request.
    with pytest.raises(ValueError, match="int32"):
        eng.generate(
            ["w1 w2 w3"],
            SamplingParams(temperature=1.0, max_tokens=4, top_k=2**31),
            use_tqdm=False,
        )

    # The refusal happens before the scheduler ever sees the request.
    assert not eng.scheduler.running and not eng.scheduler.waiting
    assert eng.scheduler.stats()["num_free_kvcache_blocks"] == before

    # And a legal request still works on the same engine.
    out = eng.generate(
        ["w1 w2 w3"], SamplingParams(temperature=0.0, max_tokens=3), use_tqdm=False
    )
    assert out[0]["token_ids"] == GREEDY_TOKENS
    assert eng.scheduler.stats()["num_free_kvcache_blocks"] == before


def test_int32_max_top_k_generates_normally(model_path):
    # A representable-but-huge top_k must behave exactly like "disabled": the
    # sampler clamps max_k to the vocabulary, so top_k=2**31-1 is greedy argmax
    # here and costs no error.
    eng = _engine(model_path)
    out = eng.generate(
        ["w1 w2 w3"],
        SamplingParams(temperature=0.0, max_tokens=3, top_k=2**31 - 1),
        use_tqdm=False,
    )
    assert out[0]["token_ids"] == GREEDY_TOKENS


def test_healthy_sampling_is_unchanged(model_path):
    eng = _engine(model_path)
    out = eng.generate(
        ["w1 w2 w3"], SamplingParams(temperature=0.7, seed=7, max_tokens=5), use_tqdm=False
    )
    assert out[0]["token_ids"] == SEEDED_TOKENS

"""A degenerate probability row must waste a token, never brick the engine.

A *legal* request can produce one without any injected tensor: the sampler
applies the CTRL repetition penalty as ``positive_logit / penalty``, and
``SamplingParams`` only requires ``penalty > 0`` (finite).  A finite penalty
such as ``1e-40`` therefore overflows fp32 for every positive logit, the row
becomes ``+inf``, ``softmax`` evaluates ``inf - inf`` and returns NaN, and
``nan_to_num`` scrubs the row to all zeros.  The old clamp left that row
unnormalised, so ``torch.multinomial`` raised "invalid multinomial
distribution (sum of probabilities <= 0)".

The raise happens *after* ``Scheduler.schedule`` allocated the step's KV
blocks, so the request is neither finished nor deallocated: the free-block
count drops on every attempt and the still-running sequence makes every
following step -- including a legal greedy ``generate`` -- raise again.  The
engine never recovers without a restart.

These tests pin the contract: such a row falls back to uniform inside its own
admissible (finite-logit) support, and an untouched engine's healthy output is
bit-identical.
"""

import tempfile

import pytest
import torch

from mini_vllm import LLM, SamplingParams
from mini_vllm.layers.sampler import Sampler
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

# Measured for these exact prompts/params.  The pre-112435 literal was
# [123] * 5: prepare_seeds handed the constant request seed to a fresh
# per-row generator on every step, so a temperature=0.7 request repeated one
# token (see mini_vllm/engine/model_runner.py:mix_seed_with_step).
HEALTHY_TOKENS = [123, 88, 104, 100, 110]


@pytest.fixture(scope="module")
def model_path():
    with tempfile.TemporaryDirectory() as d:
        build_tiny_model(d)
        yield d


def _engine(model_path):
    return LLM(model_path, **ENGINE_KWARGS)


def _sample(rows, temperatures=1.0, **kwargs):
    logits = torch.tensor(rows, dtype=torch.float32)
    temps = torch.as_tensor(temperatures, dtype=torch.float32).expand(logits.size(0)).clone()
    return [int(t) for t in Sampler()(logits, temps, **kwargs)]


VOCAB = 6
HEALTHY = [0.4, 1.1, 0.7, 2.0, 0.2, -0.3]
OTHER = [-1.5, 0.25, 3.0, 0.0, 1.25, -2.0]


# --------------------------------------------------------------------------- #
# Sampler-level contract
# --------------------------------------------------------------------------- #
def test_all_nan_row_returns_a_real_token():
    assert _sample([[float("nan")] * VOCAB])[0] in range(VOCAB)


def test_all_neg_inf_row_returns_a_real_token():
    assert _sample([[float("-inf")] * VOCAB])[0] in range(VOCAB)


def test_inf_row_returns_a_real_token():
    # inf comes out of the repetition-penalty overflow, not from a hand-built NaN.
    assert _sample([[float("inf"), 1.0, 0.5, 0.0, -1.0, -2.0]])[0] in range(VOCAB)


def test_degenerate_row_keeps_masked_tokens_out():
    # -inf marks ids banned by min_tokens; uniform fallback must not resurrect them.
    row = [0.5, float("-inf"), float("-inf"), 0.25, float("-inf"), float("nan")]
    assert _sample([row])[0] in (0, 3)


def test_degenerate_row_does_not_change_a_healthy_row():
    # The healthy row's draw must be identical to drawing it alone.
    alone = _sample([HEALTHY], seeds=[3])[0]
    mixed = _sample([HEALTHY, [float("nan")] * VOCAB], seeds=[3, -1])
    assert mixed[0] == alone


def test_greedy_row_in_a_degenerate_batch_is_still_its_argmax():
    out = _sample([HEALTHY, [float("nan")] * VOCAB], temperatures=[0.0, 1.0])
    assert out[0] == 3  # argmax(HEALTHY)


# --------------------------------------------------------------------------- #
# Engine-level: the real public API, no injected tensor
# --------------------------------------------------------------------------- #
def test_legal_repetition_penalty_cannot_brick_the_engine(model_path):
    eng = _engine(model_path)
    before = eng.scheduler.stats()["num_free_kvcache_blocks"]

    # penalty > 0 and finite: accepted by SamplingParams; overflows fp32 in the
    # sampler and makes the row non-finite.
    out = eng.generate(
        ["w1 w2 w3"],
        SamplingParams(temperature=1.0, seed=1, max_tokens=4, repetition_penalty=1e-40),
        use_tqdm=False,
    )
    assert len(out[0]["token_ids"]) == 4
    assert eng.scheduler.stats()["num_free_kvcache_blocks"] == before
    assert not eng.scheduler.running and not eng.scheduler.waiting


def test_greedy_generate_still_works_after_a_degenerate_request(model_path):
    eng = _engine(model_path)
    eng.generate(
        ["w1 w2 w3"],
        SamplingParams(temperature=1.0, max_tokens=3, repetition_penalty=1e-40),
        use_tqdm=False,
    )
    out = eng.generate(["w1 w2 w3"], SamplingParams(temperature=0.0, max_tokens=4), use_tqdm=False)
    assert out[0]["finish_reason"] in ("stop", "length")
    assert 0 < len(out[0]["token_ids"]) <= 4


def test_healthy_generate_is_bit_identical(model_path):
    eng = _engine(model_path)
    out = eng.generate(
        ["w1 w2 w3"], SamplingParams(temperature=0.7, seed=7, max_tokens=5), use_tqdm=False
    )
    assert out[0]["token_ids"] == HEALTHY_TOKENS


def test_kv_ledger_is_balanced_across_repeated_failures(model_path):
    eng = _engine(model_path)
    before = eng.scheduler.stats()["num_free_kvcache_blocks"]
    for _ in range(3):
        eng.generate(
            ["w1 w2 w3"],
            SamplingParams(temperature=1.0, max_tokens=2, repetition_penalty=1e-40),
            use_tqdm=False,
        )
    assert eng.scheduler.stats()["num_free_kvcache_blocks"] == before
    assert eng.scheduler.stats()["preemptions"] == 0


VOCAB_BAN = 8


def _all_nonfinite_rows():
    """Rows with no finite logit at all: the shape the penalty overflow makes."""
    return {
        "all_nan": [float("nan")] * VOCAB_BAN,
        "all_pos_inf": [float("inf")] * VOCAB_BAN,
        "nan_plus_banned_minus_inf": [float("nan"), float("-inf")] + [float("nan")] * (VOCAB_BAN - 2),
    }


def test_empty_support_fallback_never_draws_a_banned_id():
    # A row with no admissible (finite) logit must still honour the ban: the
    # whole-vocabulary fallback would resurrect the eos that min_tokens removed.
    banned_ids = {1}
    logits = torch.tensor([[0.0] * VOCAB_BAN], dtype=torch.float32)
    temps = torch.tensor([0.7])
    ban_ids = torch.tensor(sorted(banned_ids))
    ban_rows = torch.tensor([0])
    allowed = sorted(set(range(VOCAB_BAN)) - banned_ids)
    for name, row in _all_nonfinite_rows().items():
        drawn = set()
        for seed in range(200):
            torch.manual_seed(seed)
            drawn.add(
                int(
                    Sampler()(
                        torch.tensor([row], dtype=torch.float32),
                        temps.clone(),
                        ban_ids=ban_ids.clone(),
                        ban_rows=ban_rows.clone(),
                    ).item()
                )
            )
        assert 1 not in drawn, f"{name}: banned eos was drawn"
        assert drawn <= set(allowed), f"{name}: drew outside the allowed set: {sorted(drawn)}"

"""The engine must never emit a token id its own tokenizer cannot name.

``token_id_upper_bound`` (``mini_vllm/config.py``) is the exclusive upper bound
on ids that are addressable end to end: Qwen3-0.6B ships a 151936-row embedding
table while its tokenizer names 151669 tokens, so 267 ids in
``[151669, 151936)`` embed fine but ``convert_ids_to_tokens`` maps them to
``None`` and ``decode`` returns ``''``.  The engine already bounds every *input*
id by that number -- prompts (``LLMEngine.add_request``) and stop ids are
refused outside ``[0, vocab_bound)`` -- but the *output* side was unbounded:
``Sampler.forward`` argmaxes all 151936 columns and draws over all of them, so a
dead id could win, be appended, decode to nothing and run to ``max_tokens`` as
if the request had produced text.

``ModelRunner.run`` therefore masks the columns no token id can name before the
sampler sees them.  These tests pin both faces of that: a dead id can no longer
win, and a legal winner is byte-identical to today's choice.
"""

import torch

import pytest

#: Imported inside the tests that need it: the behavioural engine-level tests
#: below must fail on their own merits against the unfixed module (that is the
#: red face of this round), not because a module-level import fails to collect.

from mini_vllm.engine.llm_engine import LLMEngine
from mini_vllm.sampling_params import SamplingParams

#: The toy checkpoint is built with a table wider than its tokenizer (128
#: names, 136 rows), which is the shape Qwen3-0.6B has for real (151669 of
#: 151936).  Without the mask, ids 128..135 are drawable and decode to ''.
TABLE_ROWS = 136
NAMED_IDS = 128
DEAD_ID = TABLE_ROWS - 1
LEGAL_ID = 20


@pytest.fixture(scope="module")
def oversized_model(tmp_path_factory) -> str:
    from tests.tiny_model import build_tiny_model

    path = tmp_path_factory.mktemp("tiny-qwen3-wide-table")
    build_tiny_model(str(path), vocab_size=TABLE_ROWS)
    return str(path)


@pytest.fixture()
def engine(oversized_model):
    engine = LLMEngine(
        oversized_model,
        device="cpu",
        dtype="float32",
        max_model_len=128,
        max_num_seqs=2,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )
    yield engine
    engine.exit()


def _install_logits(engine, row: torch.Tensor) -> None:
    """Make the LM head return ``row`` (repeated per batched sequence).

    The seam is ``compute_logits`` -- the contract ``mask_undecodable_logits``
    documents ("the freshly materialised LM-head output") -- so the real model
    forward still runs and the mask is exercised exactly where it lives, inside
    ``ModelRunner.run_model``'s InferenceMode region.  One row of logits per
    batched sequence is the shape the sampler is handed; these tests drive one
    sequence per step.
    """

    def fake_compute_logits(hidden_states):
        assert hidden_states.dim() == 2
        return row.clone()

    engine.model_runner.model.compute_logits = fake_compute_logits


def _row_with_dead_winner(temperature_zero: bool = True) -> torch.Tensor:
    row = torch.full((1, TABLE_ROWS), -50.0)
    row[0, DEAD_ID] = 50.0
    if temperature_zero:
        row[0, LEGAL_ID] = -40.0
    return row


def test_greedy_step_cannot_emit_an_unnamed_id(engine):
    """A dead column that dominates the row must not become the sampled token."""
    _install_logits(engine, _row_with_dead_winner())
    seq = engine.add_request([3, 4, 5], SamplingParams(max_tokens=1, temperature=0.0))
    outputs, _ = engine.step()
    token_id = outputs[0].token_id
    assert token_id is not None
    assert token_id != DEAD_ID, "the sampler returned an id the tokenizer cannot decode"
    assert token_id < NAMED_IDS, f"sampled {token_id}, outside the {NAMED_IDS} named ids"
    assert seq.completion_token_ids[-1] < NAMED_IDS


def test_sampled_step_cannot_emit_an_unnamed_id(engine):
    """The non-greedy draw is bounded too: dead columns carry no probability."""
    _install_logits(engine, _row_with_dead_winner(temperature_zero=False))
    engine.add_request([3, 4, 5], SamplingParams(max_tokens=1, temperature=1.0, seed=0))
    outputs, _ = engine.step()
    token_id = outputs[0].token_id
    assert token_id is not None and token_id < NAMED_IDS


def test_legal_winner_is_unchanged(engine):
    """The accuracy face: a row won inside the named range samples as before."""
    row = torch.full((1, TABLE_ROWS), -50.0)
    row[0, DEAD_ID] = -40.0
    row[0, LEGAL_ID] = 50.0
    _install_logits(engine, row)
    engine.add_request([3, 4, 5], SamplingParams(max_tokens=1, temperature=0.0))
    outputs, _ = engine.step()
    # Compare against the unmasked decision over the legal columns only.
    assert outputs[0].token_id == int(row[0, :NAMED_IDS].argmax())


def test_mask_is_identity_on_the_named_columns():
    """Masking writes only the tail: every named logit keeps its exact value."""
    from mini_vllm.engine.model_runner import mask_undecodable_logits

    torch.manual_seed(0)
    logits = torch.randn(4, TABLE_ROWS)
    before = logits[:, :NAMED_IDS].clone()
    masked = mask_undecodable_logits(logits, NAMED_IDS)
    assert masked is logits
    assert torch.equal(masked[:, :NAMED_IDS], before)
    assert torch.isinf(masked[:, NAMED_IDS:]).all()
    assert (masked[:, NAMED_IDS:] < 0).all()


def test_masking_does_not_change_a_legal_argmax():
    """Equivalence over random rows: masked argmax == argmax over named columns."""
    from mini_vllm.engine.model_runner import mask_undecodable_logits

    torch.manual_seed(1)
    rows = torch.randn(1000, TABLE_ROWS)
    masked = mask_undecodable_logits(rows.clone(), NAMED_IDS)
    assert torch.equal(masked.argmax(dim=-1), rows[:, :NAMED_IDS].argmax(dim=-1))


@pytest.mark.parametrize("bound", [0, -1, TABLE_ROWS, TABLE_ROWS + 5])
def test_a_bound_outside_the_table_is_ignored(bound):
    """Fail open: a nonsense or full-table bound keeps today's behaviour."""
    from mini_vllm.engine.model_runner import mask_undecodable_logits

    logits = torch.zeros(2, TABLE_ROWS)
    masked = mask_undecodable_logits(logits, bound)
    assert torch.equal(masked, torch.zeros(2, TABLE_ROWS))


def test_engine_passes_the_tokenizer_bound_to_the_runner(engine):
    """The runner is told the *named* bound, not the table's row count."""
    assert engine.model_runner.vocab_bound == NAMED_IDS
    assert engine.config.vocab_size == TABLE_ROWS

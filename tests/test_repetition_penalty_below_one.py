"""``repetition_penalty`` in (0, 1) is a boost, not a no-op.

``SamplingParams`` only requires ``penalty > 0`` and the HTTP schema uses
``gt=0.0``, so a client may legitimately send 0.5 to *reward* tokens it has
already produced (CTRL: divide positive logits, multiply negative ones -- with
p < 1 that grows positive logits).  Three ``p <= 1 + eps`` tests used to treat
every p < 1 as "disabled", silently dropping the request; these tests pin the
``|p - 1| <= eps`` no-op test in all three places.
"""

import torch

from mini_vllm.engine.model_runner import ModelRunner
from mini_vllm.engine.sequence import Sequence
from mini_vllm.layers.sampler import Sampler, _apply_repetition_penalty
from mini_vllm.sampling_params import SamplingParams


def _runner_without_a_model() -> ModelRunner:
    """A ModelRunner whose only used collaborators (``_to_device``) are faked."""
    runner = ModelRunner.__new__(ModelRunner)
    runner.device = torch.device("cpu")
    runner._to_device = lambda values, dtype: torch.tensor(values, dtype=dtype)
    return runner


def test_penalty_below_one_boosts_repeated_logits():
    # CTRL with p=0.5: positive repeated logits are DIVIDED by 0.5 (x2) and
    # negative repeated ones are MULTIPLIED by 0.5 (halved, i.e. less negative).
    logits = torch.tensor([[10.0, 9.0, 8.0, -10.0]])
    out = _apply_repetition_penalty(
        logits, torch.tensor([0.5]), torch.tensor([0, 1, 3]), torch.tensor([0, 3])
    )
    assert out.tolist() == [[20.0, 18.0, 8.0, -5.0]]
    # Still a pure function: the caller's buffer (a graph view) is untouched.
    assert logits.tolist() == [[10.0, 9.0, 8.0, -10.0]]
    assert out is not logits


def test_penalty_below_one_alone_is_not_the_batch_short_circuit():
    # Regression: the whole-batch guard used to be ``penalties <= 1 + eps`` and
    # returned the input object unchanged for a batch of one 0.5 row.
    logits = torch.tensor([[1.0, 2.0, 3.0]])
    out = _apply_repetition_penalty(
        logits, torch.tensor([0.5]), torch.tensor([2]), torch.tensor([0, 1])
    )
    assert out is not logits
    assert out.tolist() == [[1.0, 2.0, 6.0]]


def test_penalty_below_one_and_above_one_are_per_row():
    # Row 0 boosts (p=0.5), row 1 punishes (p=2.0); neither may affect the other.
    logits = torch.tensor([[10.0, 9.0, 8.0, -10.0], [10.0, 9.0, 8.0, -10.0]])
    penalties = torch.tensor([0.5, 2.0])
    tokens = torch.tensor([0, 1, 3, 0, 1, 3])
    cu_seqlens = torch.tensor([0, 3, 6])
    out = _apply_repetition_penalty(logits, penalties, tokens, cu_seqlens)
    assert out[0].tolist() == [20.0, 18.0, 8.0, -5.0]
    assert out[1].tolist() == [5.0, 4.5, 8.0, -20.0]


def test_penalty_below_one_flips_greedy_choice():
    # id 1 is repeated (5.0) and id 0 is not (9.0): with p=0.5 the boosted row
    # must pick id 1 (10.0 > 9.0).  The buggy build returned id 0.
    logits = torch.tensor([[9.0, 5.0, 0.0]])
    out = Sampler()(
        logits,
        torch.tensor([0.0]),
        torch.tensor([-1]),
        torch.tensor([1.0]),
        repetition_penalties=torch.tensor([0.5]),
        token_ids=torch.tensor([1, 2]),
        cu_seqlens=torch.tensor([0, 2]),
    )
    assert out.tolist() == [1]


def test_near_one_penalty_stays_a_noop_in_both_directions():
    logits = torch.tensor([[10.0, -10.0]])
    tokens = torch.tensor([0, 1])
    cu_seqlens = torch.tensor([0, 2])
    for penalty in (1.0, 1.0 + 1e-6, 1.0 - 1e-6):
        out = _apply_repetition_penalty(
            logits, torch.tensor([penalty]), tokens, cu_seqlens
        )
        assert out is logits, penalty


def test_history_gate_keeps_rows_below_one():
    # The model runner only builds token_ids when a row needs history; a 0.5 row
    # needs it too, or the sampler never sees the repeated tokens at all.
    runner = _runner_without_a_model()
    seqs = [Sequence([1, 2, 3], SamplingParams(temperature=0.0, repetition_penalty=0.5))]

    _, _, _, penalties, token_ids, cu_seqlens = runner.prepare_sample(seqs)

    assert penalties.tolist() == [0.5]
    assert token_ids is not None and cu_seqlens is not None
    assert token_ids.tolist() == [1, 2, 3]
    assert cu_seqlens.tolist() == [0, 3]


def test_history_gate_still_skips_a_pure_unit_batch():
    runner = _runner_without_a_model()
    seqs = [Sequence([1, 2, 3], SamplingParams(temperature=0.0, repetition_penalty=1.0))]

    _, _, _, penalties, token_ids, cu_seqlens = runner.prepare_sample(seqs)

    assert penalties.tolist() == [1.0]
    assert token_ids is None and cu_seqlens is None

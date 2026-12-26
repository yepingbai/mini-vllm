"""Per-request seeding: a row's token must depend only on (seed, that row's probs).

The failure this pins is subtle: ``torch.multinomial(probs, 1)`` over a whole
batch advances ONE global stream, so a row's draw depends on how many rows
precede it and on their distributions.  Two requests that ask for the same seed
then get different tokens depending on what else happened to be in the batch --
reproducibility that evaporates exactly when the server is busy.  Per-row
generators make the draw a pure function of ``(seed, probs_row)``.
"""

import torch

from mini_vllm.engine.model_runner import ModelRunner
from mini_vllm.layers.sampler import Sampler
from mini_vllm.sampling_params import SamplingParams, check_seed_overflow
from mini_vllm.server.api_server import _candidate_params


def _logits(rows):
    return torch.tensor(rows, dtype=torch.float32)


def _sample(logits, seeds=None, greedy_temperature=1.0):
    sampler = Sampler()
    rows = logits.size(0)
    temperatures = torch.full((rows,), greedy_temperature)
    return sampler(logits, temperatures, seeds=seeds)


def test_a_row_is_independent_of_what_shares_its_batch():
    """The same row, alone and at any batch position, must yield the same token."""
    row = [0.4, 1.1, 0.7, 2.0, 0.2]
    alone = _sample(_logits([row]), seeds=torch.tensor([7]))
    crowded = _logits([[3.0, 0.1, 0.1, 0.1, 0.1], row, [0.2, 0.3, 5.0, 0.1, 0.1]])
    for _ in range(5):
        batch = _sample(crowded, seeds=torch.tensor([11, 7, 13]))
        assert int(batch[1]) == int(alone[0])


def test_same_seed_is_replayable_and_distinct_seeds_are_not_collapsed():
    row = [0.2, 0.2, 0.2, 0.2, 0.2]
    logits = _logits([row] * 8)
    seeds = torch.arange(100, 108)
    first = _sample(logits, seeds=seeds)
    second = _sample(logits, seeds=seeds)
    assert torch.equal(first, second), "same seed set must replay exactly"
    assert len(set(int(x) for x in first)) > 1, "distinct seeds must not all collapse"


def test_greedy_rows_return_the_argmax_regardless_of_seed():
    logits = _logits([[0.1, 9.0, 0.1], [0.1, 0.1, 9.0]])
    out = _sample(logits, seeds=torch.tensor([1, 2]), greedy_temperature=0.0)
    assert out.tolist() == [1, 2]


def test_seeded_rows_leave_the_global_stream_untouched():
    """A seeded draw must not consume the process-global RNG."""
    logits = _logits([[0.5, 0.5], [0.5, 0.5]])
    torch.manual_seed(1234)
    before = torch.get_rng_state()
    _sample(logits, seeds=torch.tensor([5, 6]))
    assert torch.equal(before, torch.get_rng_state())


def test_unseeded_path_still_draws_from_the_global_stream():
    logits = _logits([[0.5, 0.5], [0.5, 0.5]])
    torch.manual_seed(1234)
    before = torch.get_rng_state()
    _sample(logits)
    assert not torch.equal(before, torch.get_rng_state())


def test_a_negative_seed_falls_back_to_the_global_stream():
    """-1 marks a row that did not ask for a seed inside a partly-seeded batch."""
    row = [0.5, 0.5]
    logits = _logits([row, row])
    torch.manual_seed(99)
    before = torch.get_rng_state()
    _sample(logits, seeds=torch.tensor([-1, -1]))
    assert not torch.equal(before, torch.get_rng_state())


def test_bool_and_out_of_range_seeds_are_rejected():
    for bad in (-1, 2**63, True, 1.5, "7"):
        try:
            SamplingParams(seed=bad)
        except ValueError:
            continue
        raise AssertionError(f"SamplingParams(seed={bad!r}) should have been rejected")


def test_a_plain_seed_is_accepted():
    assert SamplingParams(seed=0).seed == 0
    assert SamplingParams(seed=2**63 - 1).seed == 2**63 - 1
    assert SamplingParams().seed is None


def test_seed_overflow_is_caught_where_n_is_known():
    check_seed_overflow(None, 8)
    check_seed_overflow(5, 1)
    check_seed_overflow(2**63 - 3, 3)
    try:
        check_seed_overflow(2**63 - 2, 3)
    except ValueError:
        pass
    else:
        raise AssertionError("seed + n - 1 past int64 should raise")


def test_candidates_of_one_request_get_distinct_seeds():
    base = SamplingParams(seed=7)
    assert _candidate_params(base, 0) is base, "candidate 0 must reuse the object"
    seeds = [_candidate_params(base, j).seed for j in range(3)]
    assert seeds == [7, 8, 9], seeds
    unseeded = SamplingParams()
    assert all(_candidate_params(unseeded, j).seed is None for j in range(3))


class _StubSeq:
    def __init__(self, seed, num_completion_tokens=0):
        self.sampling_params = SamplingParams(seed=seed)
        self.num_completion_tokens = num_completion_tokens


def test_prepare_seeds_returns_a_tensor_or_none_never_a_tuple():
    """Regresses a defect in the reviewed patch: `..., seeds` referenced itself."""
    runner = ModelRunner.__new__(ModelRunner)
    runner._to_device = lambda values, dtype: torch.tensor(values, dtype=dtype)
    assert runner.prepare_seeds([_StubSeq(None), _StubSeq(None)]) is None
    got = runner.prepare_seeds([_StubSeq(None), _StubSeq(7)])
    assert isinstance(got, torch.Tensor), f"expected a tensor, got {type(got)}"
    assert got.tolist() == [-1, 7]

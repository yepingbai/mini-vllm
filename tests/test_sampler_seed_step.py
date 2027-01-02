"""A seeded request must actually sample, step after step.

``Sampler._seeded_multinomial`` constructs a fresh ``torch.Generator`` per draw
and seeds it with the value it is handed.  ``ModelRunner.prepare_seeds`` used to
hand it the request seed unchanged, so every step restarted the stream at the
same state: with stable probabilities a ``temperature > 0`` request repeated the
same token for the whole generation (measured on the previous tree: fixed
logits, T=0.7, seed=7, 12 steps -> ``[2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2]``).

The fix advances the seed with the row's completion-token index.  These tests
pin the three properties the fix must keep: per-step independence, exact
replayability for the same (seed, step) sequence, and a completely untouched
greedy / unseeded path.
"""

import torch

from mini_vllm.engine.model_runner import ModelRunner, mix_seed_with_step
from mini_vllm.layers.sampler import Sampler
from mini_vllm.sampling_params import SamplingParams


def _logits(rows):
    return torch.tensor(rows, dtype=torch.float32)


def _run_steps(logits_row, seed, steps, temperature=0.7):
    """Drive the real sampler the way the engine does: one seed per step."""
    sampler = Sampler()
    logits = _logits([logits_row])
    temperatures = torch.full((1,), temperature)
    out = []
    for step in range(steps):
        seed_t = torch.tensor([mix_seed_with_step(seed, step)], dtype=torch.int64)
        out.append(int(sampler(logits, temperatures, seeds=seed_t)[0]))
    return out


def test_a_seeded_request_does_not_repeat_one_token():
    row = [0.2, 0.2, 0.2, 0.2, 0.2]
    tokens = _run_steps(row, seed=7, steps=12)
    assert len(set(tokens)) > 1, f"seeded temperature sampling collapsed: {tokens}"


def test_the_first_step_still_uses_the_request_seed():
    """Step 0 is left at the request seed: the first token of an existing seeded
    request must not move."""
    assert mix_seed_with_step(7, 0) == 7
    zero = [0.0, 0.0, 0.0, 0.0, 0.0]
    plain = Sampler()(_logits([zero]), torch.full((1,), 0.7), seeds=torch.tensor([7]))
    mixed = Sampler()(
        _logits([zero]),
        torch.full((1,), 0.7),
        seeds=torch.tensor([mix_seed_with_step(7, 0)]),
    )
    assert int(plain[0]) == int(mixed[0])


def test_the_same_seed_sequence_replays_exactly():
    row = [0.2, 0.2, 0.2, 0.2, 0.2]
    assert _run_steps(row, seed=11, steps=16) == _run_steps(row, seed=11, steps=16)


def test_distinct_seeds_stay_distinct_and_in_range():
    seeds = [0, 1, 7, 8, 2**63 - 1]
    for step in (0, 1, 5, 512):
        derived = [mix_seed_with_step(s, step) for s in seeds]
        assert all(v >= 0 for v in derived), derived
        assert len(set(derived)) == len(seeds), (step, derived)
    # torch accepts the derived value (int64, non-negative).
    torch.Generator().manual_seed(mix_seed_with_step(2**63 - 1, 2**20 - 1))


def test_per_step_seeds_do_not_collide_across_a_generation():
    got = [mix_seed_with_step(3, step) for step in range(256)]
    assert len(set(got)) == len(got)


class _StubSeq:
    def __init__(self, seed, num_completion_tokens=0):
        self.sampling_params = SamplingParams(seed=seed)
        self.num_completion_tokens = num_completion_tokens


def _runner():
    runner = ModelRunner.__new__(ModelRunner)
    runner._to_device = lambda values, dtype: torch.tensor(values, dtype=dtype)
    return runner


def test_prepare_seeds_advances_with_the_completion_index():
    runner = _runner()
    got = runner.prepare_seeds([_StubSeq(7, 0), _StubSeq(7, 3), _StubSeq(None, 9)])
    assert isinstance(got, torch.Tensor)
    assert got.tolist() == [7, mix_seed_with_step(7, 3), -1]
    assert got.tolist()[1] != 7


def test_prepare_seeds_is_none_and_allocation_free_when_nothing_is_seeded():
    runner = _runner()
    assert runner.prepare_seeds([_StubSeq(None, 0), _StubSeq(None, 64)]) is None


def test_greedy_is_byte_identical_and_never_touches_the_seed_path():
    logits = _logits([[0.1, 9.0, 0.1], [0.1, 0.1, 9.0]])
    temperatures = torch.zeros(2)
    plain = Sampler()(logits, temperatures)
    seeded = Sampler()(logits, temperatures, seeds=torch.tensor([1, 2]))
    assert plain.tolist() == [1, 2] == seeded.tolist()


def test_unseeded_batch_still_draws_from_the_global_stream():
    logits = _logits([[0.5, 0.5]])
    torch.manual_seed(1234)
    before = torch.get_rng_state()
    Sampler()(logits, torch.full((1,), 0.7))
    assert not torch.equal(before, torch.get_rng_state())

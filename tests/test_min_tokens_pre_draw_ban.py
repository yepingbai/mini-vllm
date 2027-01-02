"""min_tokens must keep eos/stop out of the completion, not merely delay finishing.

``Scheduler._finish_reason`` compares ``num_completion_tokens`` *after*
``postprocess`` appended the token, so on its own it lets the eos/stop token into
the completion and only declines to end the request.  These tests pin the logit
level ban that runs before the draw, and its default-path no-op.
"""

from types import SimpleNamespace

import pytest
import torch

from mini_vllm.engine.model_runner import ModelRunner
from mini_vllm.engine.sequence import Sequence
from mini_vllm.layers.sampler import Sampler
from mini_vllm.sampling_params import SamplingParams


class _RunnerStub:
    """``prepare_bans`` only needs the config and the device-transfer helper."""

    prepare_bans = ModelRunner.prepare_bans

    def __init__(self, eos: int = 1, vocab_size: int = 8):
        self.config = SimpleNamespace(eos=eos, vocab_size=vocab_size)
        self.device = "cpu"

    def _to_device(self, values, dtype):
        return torch.tensor(values, dtype=dtype)


def make_seq(min_tokens: int = 0, completion_tokens: int = 0, **params) -> Sequence:
    params.setdefault("ignore_eos", True)
    seq = Sequence([1, 2, 3], SamplingParams(min_tokens=min_tokens, **params))
    for token_id in range(completion_tokens):
        seq.append_token(100 + token_id)
    return seq


def banned(seqs, eos=1, vocab_size=8):
    runner = _RunnerStub(eos=eos, vocab_size=vocab_size)
    ids, rows = runner.prepare_bans(seqs)
    if ids is None:
        return set()
    return set(zip(rows.tolist(), ids.tolist()))


def test_eos_in_window_is_never_drawn():
    # min_tokens=3 with ignore_eos=False: eos is banned while n + 1 < 3, i.e. for
    # n = 0 and n = 1, and legal from n = 2 on -- exactly _finish_reason's window.
    seq = make_seq(min_tokens=3, ignore_eos=False)
    assert banned([seq]) == {(0, 1)}

    seq = make_seq(min_tokens=3, completion_tokens=1, ignore_eos=False)
    assert banned([seq]) == {(0, 1)}

    seq = make_seq(min_tokens=3, completion_tokens=2, ignore_eos=False)
    assert banned([seq]) == set()


def test_mixed_batch_bans_only_the_in_window_row():
    row0 = make_seq(min_tokens=5, ignore_eos=False)
    row1 = make_seq(min_tokens=0, ignore_eos=False)
    assert banned([row0, row1]) == {(0, 1)}


def test_a_banned_eos_is_never_sampled():
    # eos is the argmax; the ban forces the runner-up, on the greedy path and,
    # seeded, on the temperature path.
    logits = torch.tensor([[0.0, 9.0, 1.0]])
    greedy = Sampler()(
        logits.clone(),
        torch.tensor([0.0]),
        ban_ids=torch.tensor([1]),
        ban_rows=torch.tensor([0]),
    )
    assert greedy.tolist() == [2]

    torch.manual_seed(0)
    sampled = {
        int(
            Sampler()(
                logits.clone(),
                torch.tensor([0.7]),
                ban_ids=torch.tensor([1]),
                ban_rows=torch.tensor([0]),
            ).item()
        )
        for _ in range(50)
    }
    assert 1 not in sampled


@pytest.mark.parametrize(
    "ignore_eos,stop_ids,eos,expected",
    [
        (False, [], 1, {(0, 1)}),  # eos banned
        (True, [], 1, set()),  # ignore_eos: eos is not a stopper, so never banned
        (True, [1], 1, {(0, 1)}),  # an explicit stop id wins over ignore_eos
        (False, [6], 1, {(0, 1), (0, 6)}),
        (False, [], -1, set()),  # -1 sentinel is filtered, never negative-indexed
        (False, [99], 1, {(0, 1)}),  # out-of-vocabulary stop id dropped, not clamped
    ],
)
def test_ban_set_follows_ignore_eos_and_stop_ids(ignore_eos, stop_ids, eos, expected):
    seq = make_seq(min_tokens=4, ignore_eos=ignore_eos, stop_token_ids=stop_ids)
    assert banned([seq], eos=eos) == expected


def test_full_vocab_ban_is_skipped_instead_of_all_inf():
    # A row whose ban set covers the whole vocab would be all -inf: greedy would
    # silently return token 0 and multinomial would raise.  Skip the row instead.
    seq = make_seq(min_tokens=4, ignore_eos=False, stop_token_ids=[0, 1, 2])
    assert banned([seq], vocab_size=3) == set()


def test_default_path_is_bit_identical_and_allocates_nothing():
    logits = torch.tensor([[0.1, 9.0, 0.5, 1.0], [3.0, 0.2, 0.1, 0.4]])
    temperatures = torch.tensor([0.0, 0.0])

    baseline = Sampler()(logits.clone(), temperatures)
    with_kwargs = Sampler()(logits.clone(), temperatures, ban_ids=None, ban_rows=None)
    assert torch.equal(baseline, with_kwargs)
    assert banned([make_seq(), make_seq()]) == set()


def test_ban_never_mutates_the_caller_logits():
    # logits may alias the persistent CUDA-graph output buffer, where .float() is
    # an identity for float32, so the ban has to be out-of-place.
    logits = torch.tensor([[0.0, 9.0, 1.0]])
    snapshot = logits.clone()
    Sampler()(
        logits,
        torch.tensor([0.0]),
        ban_ids=torch.tensor([1]),
        ban_rows=torch.tensor([0]),
    )
    assert torch.equal(logits, snapshot)

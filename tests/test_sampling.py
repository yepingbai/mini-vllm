import pytest
import torch

from mini_vllm.layers.sampler import Sampler, _apply_repetition_penalty, _apply_top_k, _apply_top_p
from mini_vllm.sampling_params import SamplingParams


def test_greedy_returns_argmax():
    logits = torch.tensor([[0.1, 2.0, -1.0, 5.0, 0.0]])
    temperatures = torch.tensor([0.0])
    out = Sampler()(logits, temperatures, torch.tensor([-1]), torch.tensor([1.0]))
    assert out.tolist() == [3]


def test_greedy_ignores_top_k_and_top_p():
    logits = torch.tensor([[0.1, 2.0, -1.0, 5.0, 0.0]])
    out = Sampler()(logits, torch.tensor([0.0]), torch.tensor([1]), torch.tensor([0.01]))
    assert out.tolist() == [3]


def test_sampling_respects_top_k():
    torch.manual_seed(0)
    logits = torch.tensor([[0.0, 10.0, 9.9, -100.0, -100.0]])
    temperatures = torch.tensor([1.0])
    seen = set()
    for _ in range(200):
        out = Sampler()(logits, temperatures, torch.tensor([1]), torch.tensor([1.0]))
        seen.add(int(out))
    assert seen <= {1}


def test_sampling_only_returns_finite_tokens():
    torch.manual_seed(0)
    logits = torch.zeros(4, 8)
    out = Sampler()(logits, torch.full((4,), 1.0), torch.full((4,), -1), torch.ones(4))
    assert out.shape == (4,)
    assert out.min() >= 0 and out.max() < 8


def test_top_k_masks_everything_but_k():
    logits = torch.tensor([[1.0, 2.0, 3.0, 4.0, 5.0]])
    filtered = _apply_top_k(logits, torch.tensor([2]))
    kept = (filtered > float("-inf")).sum(dim=-1)
    assert kept.tolist() == [2]
    assert filtered[0, 4] == 5.0 and filtered[0, 3] == 4.0


def test_top_k_larger_than_vocab_is_noop():
    logits = torch.tensor([[1.0, 2.0, 3.0]])
    filtered = _apply_top_k(logits, torch.tensor([99]))
    assert torch.equal(filtered, logits)


def test_top_p_keeps_nucleus():
    # Probabilities are dominated by the two largest logits.
    logits = torch.tensor([[10.0, 9.0, -10.0, -10.0]])
    filtered = _apply_top_p(logits, torch.tensor([0.5]))
    assert filtered[0, 0] > float("-inf")
    # The single most likely token already exceeds 0.5 of the mass.
    assert filtered[0, 2] == float("-inf")
    assert filtered[0, 3] == float("-inf")


def test_top_p_one_is_noop():
    logits = torch.tensor([[1.0, 2.0, 3.0]])
    assert torch.equal(_apply_top_p(logits, torch.tensor([1.0])), logits)


def test_sampling_params_defaults():
    params = SamplingParams()
    assert params.max_tokens == 64
    assert params.temperature == 1.0
    assert params.top_k == -1 and params.top_p == 1.0
    assert not params.greedy


def test_temperature_zero_is_greedy():
    assert SamplingParams(temperature=0.0).greedy
    assert SamplingParams(temperature=1e-9).greedy
    assert not SamplingParams(temperature=0.7).greedy


def test_max_stop_len():
    assert SamplingParams(stop=["ab", "abcd"]).max_stop_len == 4
    assert SamplingParams(stop=None).max_stop_len == 0
    assert SamplingParams(stop="abc").max_stop_len == 3


def test_negative_max_tokens_rejected():
    with pytest.raises(ValueError):
        SamplingParams(max_tokens=0)
    with pytest.raises(ValueError):
        SamplingParams(temperature=-1.0)


def test_sampler_batch_mixes_greedy_and_sampling():
    torch.manual_seed(0)
    logits = torch.tensor(
        [
            [5.0, 0.0, 0.0],
            [0.0, 0.0, 5.0],
        ]
    )
    temperatures = torch.tensor([0.0, 1.0])
    top_ks = torch.tensor([-1, 1])
    out = Sampler()(logits, temperatures, top_ks, torch.ones(2))
    assert out[0].item() == 0
    assert out[1].item() == 2


def test_repetition_penalty_lowers_repeated_logits():
    logits = torch.tensor([[10.0, 9.0, 8.0, 0.0]])
    penalized = _apply_repetition_penalty(
        logits, torch.tensor([2.0]), torch.tensor([0, 1]), torch.tensor([0, 2])
    )
    assert penalized.tolist() == [[5.0, 4.5, 8.0, 0.0]]
    assert int(penalized.argmax()) == 2
    # The input tensor is left untouched (it may alias a graph buffer).
    assert logits.tolist() == [[10.0, 9.0, 8.0, 0.0]]


def test_repetition_penalty_multiplies_negative_logits():
    logits = torch.tensor([[-10.0, 0.0]])
    penalized = _apply_repetition_penalty(
        logits, torch.tensor([2.0]), torch.tensor([0]), torch.tensor([0, 1])
    )
    assert penalized.tolist() == [[-20.0, 0.0]]


def test_repetition_penalty_is_per_row():
    logits = torch.tensor([[10.0, 0.0], [10.0, 0.0]])
    penalties = torch.tensor([1.0, 2.0])
    tokens = torch.tensor([0, 0])
    cu_seqlens = torch.tensor([0, 1, 2])
    penalized = _apply_repetition_penalty(logits, penalties, tokens, cu_seqlens)
    assert penalized[0].tolist() == [10.0, 0.0]
    assert penalized[1].tolist() == [5.0, 0.0]


def test_repetition_penalty_respects_row_spans():
    # Row 0 owns tokens[0:1] = [0], row 1 owns tokens[1:3] = [1, 2].
    logits = torch.tensor([[10.0, 10.0, 10.0], [10.0, 10.0, 10.0]])
    penalized = _apply_repetition_penalty(
        logits, torch.tensor([2.0, 2.0]), torch.tensor([0, 1, 2]), torch.tensor([0, 1, 3])
    )
    assert penalized[0].tolist() == [5.0, 10.0, 10.0]
    assert penalized[1].tolist() == [10.0, 5.0, 5.0]


def test_repetition_penalty_disabled_is_noop():
    logits = torch.tensor([[1.0, 2.0, 3.0]])
    out = _apply_repetition_penalty(logits, torch.tensor([1.0]), torch.tensor([0]), torch.tensor([0, 1]))
    assert out is logits


def test_sampler_applies_repetition_penalty():
    logits = torch.tensor([[10.0, 9.0, 8.0]])
    out = Sampler()(
        logits,
        torch.tensor([0.0]),
        torch.tensor([-1]),
        torch.tensor([1.0]),
        repetition_penalties=torch.tensor([2.0]),
        token_ids=torch.tensor([0, 1]),
        cu_seqlens=torch.tensor([0, 2]),
    )
    assert out.tolist() == [2]


def test_sampler_accepts_no_history():
    logits = torch.tensor([[1.0, 5.0, 3.0]])
    out = Sampler()(logits, torch.tensor([0.0]), torch.tensor([-1]), torch.tensor([1.0]))
    assert out.tolist() == [1]


def test_sampling_params_validate_repetition_penalty():
    assert SamplingParams(repetition_penalty=1.5).repetition_penalty == 1.5
    with pytest.raises(ValueError):
        SamplingParams(repetition_penalty=0)


def test_sampling_params_treats_top_k_zero_as_disabled():
    """vLLM's preferred "disabled" spelling (``0``) must normalise, not raise.

    The sampler kernel already defines ``top_k <= 0`` as "keep the whole row"
    (``_apply_top_k``), and vLLM upstream documents ``0`` as the preferred way
    to disable the filter while quietly accepting ``-1``.  Rejecting ``0`` at
    the validator made the HTTP schema, the validator and the kernel disagree
    at exactly one value.
    """
    assert SamplingParams(top_k=0).top_k == -1
    assert SamplingParams(top_k=-1).top_k == -1
    assert SamplingParams(top_k=3).top_k == 3
    with pytest.raises(ValueError):
        SamplingParams(top_k=-2)


def test_top_k_zero_and_minus_one_are_bit_identical():
    """The coercion is only safe because the kernel treats 0 and -1 the same."""
    torch.manual_seed(0)
    logits = torch.randn(4, 16)
    assert torch.equal(_apply_top_k(logits, torch.tensor([0])), logits)
    assert torch.equal(_apply_top_k(logits, torch.tensor([0])), _apply_top_k(logits, torch.tensor([-1])))

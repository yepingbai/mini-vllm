"""The greedy short-circuit must not return an id a legal penalty was suppressing.

``repetition_penalty`` only has to be positive and finite in float64
(``SamplingParams``), and the runner casts the per-row penalties to float32
(``mini_vllm/engine/model_runner.py:579``), so ``1e40`` arrives as ``+inf``.
``_apply_repetition_penalty`` then applies CTRL's rule with
``torch.where(row > 0, row / penalty, row * penalty)`` (``sampler.py:64``): a
positive logit becomes ``0.0``, a negative one ``-inf``, and a logit of exactly
``0.0`` becomes ``0.0 * inf = NaN``.

NaN wins the reduction in ``torch.argmax``, and the greedy short-circuit
(``sampler.py:151-153``) returns before the only finiteness guard in the file
(``sampler.py:161``, which exists only on the ``temperature > 0`` branch), so the
drawn token is the penalised id -- the very token the client asked to suppress.
The scrub has to happen where the NaN is created, and it must be an exact
identity for every finite penalty.
"""

import torch

from mini_vllm.layers.sampler import Sampler, _apply_repetition_penalty

# A logit of exactly 0.0 on the penalised id is the only input that makes
# ``0.0 * inf``; the other two entries keep the row decidable in greedy mode.
LOGITS = torch.tensor([[2.0, 0.0, 1.0]])
TOKENS = torch.tensor([1])
CU_SEQLENS = torch.tensor([0, 1])


def _penalised(penalty: float) -> torch.Tensor:
    return _apply_repetition_penalty(
        LOGITS, torch.tensor([penalty], dtype=torch.float32), TOKENS, CU_SEQLENS
    )


def _draw(temperatures, penalty, logits=LOGITS, tokens=TOKENS, cu_seqlens=CU_SEQLENS):
    # ``repetition_penalties`` is one scalar *per batch row* (sampler.py:56).
    penalties = [penalty] * len(temperatures) if not isinstance(penalty, list) else penalty
    return Sampler()(
        logits.clone(),
        torch.tensor(temperatures, dtype=torch.float32),
        torch.tensor([-1] * len(temperatures)),
        torch.tensor([1.0] * len(temperatures)),
        repetition_penalties=torch.tensor(penalties, dtype=torch.float32),
        token_ids=tokens,
        cu_seqlens=cu_seqlens,
    )


def test_infinite_penalty_leaves_no_nan_on_the_penalised_id():
    row = _penalised(1e40)
    assert not bool(torch.isnan(row).any()), row
    assert row.tolist() == [[2.0, float("-inf"), 1.0]]


def test_greedy_inf_penalty_zero_logit_does_not_return_penalised_id():
    # On the unfixed build this returns 1: argmax sees [[2.0, nan, 1.0]] and NaN
    # wins the reduction, so the penalised id is emitted.
    out = _draw([0.0], 1e40)
    assert out.tolist() == [0], out


def test_mixed_batch_greedy_row_does_not_return_penalised_id():
    # The tail ``torch.where(greedy, logits.argmax(dim=-1), samples)``
    # (sampler.py:214) argmaxes the same unscrubbed row, so a mixed batch needs
    # the same guarantee as an all-greedy one.
    logits = torch.tensor([[2.0, 0.0, 1.0], [2.0, 0.0, 1.0]])
    tokens = torch.tensor([1, 1])
    cu_seqlens = torch.tensor([0, 1, 2])
    out = _draw([0.0, 1.0], 1e40, logits=logits, tokens=tokens, cu_seqlens=cu_seqlens)
    assert out[0].item() == 0, out
    assert out[1].item() in range(3), out


def test_sampled_row_with_penalty_does_not_return_penalised_id():
    out = _draw([1.0], 1e40)
    assert out.item() in (0, 2), out


def test_finite_penalties_are_bit_identical():
    # 0.0 * finite == 0.0, so the scrub must be an exact identity here -- this is
    # what makes a one-line fix safe for the accuracy corpus and the gate.
    logits = torch.tensor([[2.0, 0.0, 1.0, -4.0], [3.0, -2.0, 0.0, 5.0]])
    tokens = torch.tensor([0, 1, 3, 1, 2])
    cu_seqlens = torch.tensor([0, 3, 5])
    # Penalties outside the file's own ``|p - 1| <= 1e-5`` no-op window
    # (sampler.py:51-58); inside it the row is never touched at all.
    for penalty in (0.5, 2.0, 8.0):
        got = _apply_repetition_penalty(
            logits, torch.tensor([penalty, penalty]), tokens, cu_seqlens
        )
        for i, (start, end) in enumerate(((0, 3), (3, 5))):
            row = logits[i]
            ids = tokens[start:end].unique()
            want = torch.where(row[ids] > 0, row[ids] / penalty, row[ids] * penalty)
            assert torch.equal(got[i, ids], want), (penalty, i, got, want)
        # Untouched entries must not have been rewritten, including the exact 0.0.
        assert torch.equal(got[0, 1], logits[0, 1])


def test_penalty_inside_the_noop_window_stays_untouched():
    # ``|p - 1| <= 1e-5`` short-circuits the whole function (sampler.py:51-58);
    # the scrub must not resurrect that path's identity.
    got = _penalised(1.0 + 1e-6)
    assert torch.equal(got, LOGITS), got


def test_reward_overflow_keeps_its_plus_inf_behaviour():
    # ``penalty < 1e-38`` is legal and overflows a *positive* penalised logit to
    # +inf; the scrub must pass +inf through so the temperature>0 degenerate path
    # (sampler.py:161-203) keeps owning that case.
    logits = torch.tensor([[2.0, 3.0, 1.0]])
    tokens = torch.tensor([1])
    cu_seqlens = torch.tensor([0, 1])
    row = _apply_repetition_penalty(
        logits, torch.tensor([1e-40], dtype=torch.float32), tokens, cu_seqlens
    )
    assert row[0, 1].item() == float("inf"), row
    assert row[0, [0, 2]].tolist() == [2.0, 1.0], row
    out = _draw([1.0], 1e-40, logits=logits, tokens=tokens, cu_seqlens=cu_seqlens)
    assert out.item() in (0, 2), out

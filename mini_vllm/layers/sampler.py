"""Token sampler: greedy, temperature, top-k and nucleus (top-p)."""

import torch
import torch.nn.functional as F
from torch import nn

from mini_vllm.platform import maybe_compile


def _apply_top_k(logits: torch.Tensor, top_k: torch.Tensor) -> torch.Tensor:
    # ``top_k <= 0`` (-1 = disabled) means "keep the whole row".  The mask below
    # is per row: a disabled row sharing the batch with enabled rows must stay a
    # no-op instead of being clamped to k=1 (which would silently make it greedy).
    active = top_k > 0
    if not bool(active.any()):
        return logits
    max_k = min(int(top_k.max().item()), logits.size(-1))
    # ``clamp`` only guarantees a valid gather index for the inactive rows; the
    # ``active`` mask, not the clamped k, decides whether a row is filtered.
    k = top_k.clamp(min=1, max=max_k).unsqueeze(1)
    # The k-th largest value is the cut-off; ties are kept, which is harmless.
    thresholds = torch.topk(logits, max_k, dim=-1).values.gather(1, (k - 1).long())
    return logits.masked_fill((logits < thresholds) & active.unsqueeze(1), float("-inf"))


def _apply_repetition_penalty(
    logits: torch.Tensor,
    penalties: torch.Tensor,
    token_ids: torch.Tensor | None,
    cu_seqlens: torch.Tensor | None,
) -> torch.Tensor:
    """CTRL repetition penalty: divide positive logits, multiply negative ones.

    ``penalty < 1`` is a *boost* (positive logits grow, negative shrink), so the
    no-op test must be ``|p - 1| <= eps`` and not ``p <= 1 + eps``; otherwise a
    client that legitimately asks for a reward (0 < p < 1, accepted by
    ``SamplingParams`` and the HTTP schema's ``gt=0``) is silently ignored.
    """
    if token_ids is None or cu_seqlens is None:
        return logits
    if bool((penalties - 1.0).abs().le(1e-5).all()):
        return logits
    # `logits` may be a view of a persistent CUDA-graph buffer, so never mutate it.
    logits = logits.clone()
    for i in range(logits.size(0)):
        penalty = float(penalties[i])
        if abs(penalty - 1.0) <= 1e-5:
            continue
        start, end = int(cu_seqlens[i]), int(cu_seqlens[i + 1])
        if start == end:
            continue
        ids = token_ids[start:end].unique()
        row = logits[i, ids]
        logits[i, ids] = torch.where(row > 0, row / penalty, row * penalty)
    return logits


def _apply_top_p(logits: torch.Tensor, top_p: torch.Tensor) -> torch.Tensor:
    if bool((top_p >= 1.0).all()):
        return logits
    sorted_logits, indices = torch.sort(logits, dim=-1, descending=True)
    probs = F.softmax(sorted_logits, dim=-1)
    # Keep every token that starts inside the nucleus (plus the boundary token).
    drop = (probs.cumsum(dim=-1) - probs) > top_p.unsqueeze(1)
    sorted_logits = sorted_logits.masked_fill(drop, float("-inf"))
    out = torch.full_like(logits, float("-inf"))
    out.scatter_(1, indices, sorted_logits)
    return out


class Sampler(nn.Module):
    @maybe_compile
    def forward(
        self,
        logits: torch.Tensor,
        temperatures: torch.Tensor,
        top_ks: torch.Tensor | None = None,
        top_ps: torch.Tensor | None = None,
        repetition_penalties: torch.Tensor | None = None,
        token_ids: torch.Tensor | None = None,
        cu_seqlens: torch.Tensor | None = None,
        *,
        ban_ids: torch.Tensor | None = None,
        ban_rows: torch.Tensor | None = None,
    ) -> torch.Tensor:
        logits = logits.float()
        if repetition_penalties is not None:
            logits = _apply_repetition_penalty(logits, repetition_penalties, token_ids, cu_seqlens)
        # min_tokens: banned ids (eos / stop) are removed BEFORE the greedy
        # short-circuit so they cannot be drawn at all, instead of being drawn and
        # then rejected by Scheduler._finish_reason while still being appended.
        # The guard must be the static ``ban_ids is None`` test: torch.compile is on
        # by default on CUDA, and a data-dependent check here would sync and graph
        # break on every decode step.  Out-of-place because ``logits`` may be a view
        # of the persistent CUDA-graph output buffer (``.float()`` is an identity for
        # float32), the same reason ``_apply_repetition_penalty`` copies.
        if ban_ids is not None:
            logits = logits.index_put(
                (ban_rows, ban_ids),
                torch.full(
                    (ban_ids.numel(),),
                    float("-inf"),
                    dtype=logits.dtype,
                    device=logits.device,
                ),
            )
        greedy = temperatures <= 1e-5
        if bool(greedy.all()):
            return logits.argmax(dim=-1)

        scaled = logits / temperatures.clamp_min(1e-5).unsqueeze(1)
        if top_ks is not None:
            scaled = _apply_top_k(scaled, top_ks)
        if top_ps is not None:
            scaled = _apply_top_p(scaled, top_ps)
        probs = F.softmax(scaled, dim=-1)
        if not bool(torch.isfinite(probs).all()):  # pragma: no cover - degenerate logits
            probs = torch.nan_to_num(probs)
            probs = probs / probs.sum(dim=-1, keepdim=True).clamp_min_(1e-20)
        samples = torch.multinomial(probs, num_samples=1).squeeze(1)
        return torch.where(greedy, logits.argmax(dim=-1), samples)

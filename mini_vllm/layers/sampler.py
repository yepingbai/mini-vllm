"""Token sampler: greedy, temperature, top-k and nucleus (top-p)."""

import torch
import torch.nn.functional as F
from torch import nn

from mini_vllm.platform import maybe_compile


def _first_admissible_token(
    logits: torch.Tensor,
    ban_ids: torch.Tensor | None,
    ban_rows: torch.Tensor | None,
) -> torch.Tensor:
    """Lowest-id token that no ban covers, per row.

    Used only for rows whose logits are wholly non-finite, where the banned and
    the degenerate ids carry the same ``-inf`` and the ban set therefore has to
    be read from its own bookkeeping.  A row whose bans cover the whole
    vocabulary has no admissible id and falls back to 0, matching the
    ``temperature > 0`` branch, which only uses the whole vocabulary when
    nothing else is left.
    """
    vocab = logits.size(-1)
    admissible = torch.ones_like(logits, dtype=torch.bool)
    if ban_ids is not None:
        admissible[ban_rows, ban_ids] = False
    ids = torch.arange(vocab, device=logits.device, dtype=torch.long).expand_as(admissible)
    first = torch.where(admissible, ids, torch.full_like(ids, vocab)).amin(dim=-1)
    return torch.where(first >= vocab, torch.zeros_like(first), first)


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
    k = top_k.clamp(min=1, max=max_k)
    # The cut has two jobs: keep exactly k tokens (a pure value threshold keeps
    # every tie at the cut-off, so top_k == 1 would not be greedy) and keep the
    # choice INDEPENDENT of the batch.  ``topk``'s tie order is unspecified and
    # depends on the k it is asked for, so ranking by index made a row's kept set
    # follow the batch-wide max_k -- the same request sampled a different token
    # depending on its neighbours.  So: cut by VALUE, then fill the tie group at
    # the cut-off in ascending index order until the row holds exactly k.
    cut = torch.topk(logits, max_k, dim=-1).values.gather(1, (k - 1).unsqueeze(1))
    above = logits > cut
    tied = logits == cut
    room = (k.unsqueeze(1) - above.sum(dim=-1, keepdim=True)).clamp(min=0)
    mask = above | (tied & (tied.long().cumsum(dim=-1) <= room))
    return logits.masked_fill(~mask & active.unsqueeze(1), float("-inf"))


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
        patched = torch.where(row > 0, row / penalty, row * penalty)
        # ``penalty`` only has to be positive and finite in float64
        # (``SamplingParams``, the HTTP schema's ``gt=0``), so the runner's fp32
        # cast can hand us ``+inf``; a logit of exactly ``0.0`` then becomes
        # ``0.0 * inf == NaN``.  NaN wins ``torch.argmax``'s reduction and the
        # greedy short-circuit below returns before the only finiteness guard in
        # this file (which lives on the ``temperature > 0`` branch), so the drawn
        # token would be the very id the client asked to suppress.  Scrub where
        # the NaN is made, and only that slice: for every finite penalty this is
        # an exact identity, and ``+inf`` / ``-inf`` must be passed through
        # explicitly because the default ``nan_to_num`` clamps them to
        # +-float32 max, which would change the degenerate path's support set.
        logits[i, ids] = torch.nan_to_num(
            patched, nan=float("-inf"), posinf=float("inf"), neginf=float("-inf")
        )
    return logits


def _apply_top_p(logits: torch.Tensor, top_p: torch.Tensor) -> torch.Tensor:
    if bool((top_p >= 1.0).all()):
        return logits
    sorted_logits, indices = torch.sort(logits, dim=-1, descending=True)
    probs = F.softmax(sorted_logits, dim=-1)
    # Keep every token that starts inside the nucleus (plus the boundary token).
    # ``top_p < 1.0`` is the complement of the whole-batch fast path above: a row
    # whose own threshold is 1.0 asked for no nucleus, so it must not be filtered
    # just because a sibling row took the slow path.  Without the conjunct the
    # row loses whatever the fp32 exclusive prefix sum rounds above 1.0 -- 548 of
    # 151,936 positions on a random row, all of the tail's mass.
    drop = ((probs.cumsum(dim=-1) - probs) > top_p.unsqueeze(1)) & (
        top_p < 1.0
    ).unsqueeze(1)
    sorted_logits = sorted_logits.masked_fill(drop, float("-inf"))
    out = torch.full_like(logits, float("-inf"))
    out.scatter_(1, indices, sorted_logits)
    return out


@torch.compiler.disable  # Python loop + Generator: keep it out of the compiled region
def _seeded_multinomial(
    probs: torch.Tensor, seeds: torch.Tensor, greedy: torch.Tensor
) -> torch.Tensor:
    """Draw one token per row from that row's own generator.

    ``torch.multinomial(probs, ...)`` over the whole batch advances one shared
    stream, so a row's token depends on how many rows precede it.  One generator
    per row makes each row's draw a pure function of (seed, that row's probs).
    Greedy rows return the argmax and never construct or advance a generator;
    a negative seed (row explicitly unseeded) falls back to the global stream.
    """
    out = probs.argmax(dim=-1)
    for i in range(probs.size(0)):
        if bool(greedy[i]):
            continue
        seed = int(seeds[i])
        if seed < 0:
            out[i] = torch.multinomial(probs[i], num_samples=1)
            continue
        generator = torch.Generator(device=probs.device)
        generator.manual_seed(seed)
        out[i] = torch.multinomial(probs[i], num_samples=1, generator=generator)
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
        seeds: torch.Tensor | None = None,
        vocab_size: int | None = None,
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
        # Both ``argmax`` call sites below read this tensor, and neither is
        # guarded: the all-greedy short-circuit returns before the finiteness
        # check (which lives on the ``temperature > 0`` branch and scrubs
        # ``probs``, not ``logits``), and the mixed-batch tail re-argmaxes the
        # greedy rows of the same unscrubbed tensor.  ``argmax`` propagates NaN
        # (every comparison against NaN is false, so the first NaN wins the
        # reduction) and prefers ``+inf``, so one overflowed logit silently
        # rewrites the token -- and ``benchmarks/bench_gate.py`` runs every row
        # greedy, so this is the frozen measurement path rather than a corner.
        # Scrub once, here, so a single statement covers both sites.  ``+inf`` /
        # ``-inf`` are passed through explicitly, exactly as in
        # ``_apply_repetition_penalty``: the default ``nan_to_num`` would clamp
        # them to +-float32 max, which would resurrect a ``-inf`` ban (no finite
        # logit is below float32 max) and rob ``+inf`` of its rank.  For every
        # finite row this is an exact identity.
        logits = torch.nan_to_num(
            logits, nan=float("-inf"), posinf=float("inf"), neginf=float("-inf")
        )
        # ``argmax`` cannot see a ban.  A row whose every logit is non-finite --
        # all NaN from a legal overflow, or a genuine all-``-inf`` row -- is
        # scrubbed to all ``-inf`` above, and a ban writes exactly that same
        # ``-inf``, so after this point the two are indistinguishable and the
        # tie resolves to index 0, which may be a banned eos/stop id that
        # ``min_tokens`` removed on purpose.  The ``temperature > 0`` branch
        # below already fails closed inside the row's own support; the greedy
        # path must do the same, deciding from the ban bookkeeping instead of
        # from the already-erased logits.  ``max`` returns the same indices as
        # ``argmax`` and its values are what make a degenerate row visible, so
        # the all-finite path still pays a single reduction.
        best, greedy_tokens = logits.max(dim=-1)
        broken = torch.isneginf(best)
        if bool(broken.any()):
            greedy_tokens = torch.where(
                broken,
                _first_admissible_token(logits, ban_ids, ban_rows),
                greedy_tokens,
            )
        greedy = temperatures <= 1e-5
        if bool(greedy.all()):
            return greedy_tokens

        scaled = logits / temperatures.clamp_min(1e-5).unsqueeze(1)
        # The lm_head width is not the addressable vocabulary: Qwen3-0.6B ships a
        # 151936-row table while its tokenizer names 151669 ids, so a tail id
        # embeds fine but decodes to ``''``.  ``token_id_upper_bound`` already
        # bounds prompt ids and stop ids; without this mask the temperature > 0
        # branch draws over the whole table and can return an id no client can
        # name.  Only this branch is touched -- the all-greedy case returned above
        # and the mixed-batch rows are re-selected from ``greedy_tokens`` below --
        # so the frozen fp32 greedy path stays byte-identical.  Masking happens
        # before top-k/top-p so they rank inside the valid domain instead of
        # spending the budget on ids that are about to be removed.
        if vocab_size is not None and vocab_size < scaled.size(-1):
            scaled = scaled.masked_fill(
                torch.arange(scaled.size(-1), device=scaled.device) >= vocab_size,
                float("-inf"),
            )
        if top_ks is not None:
            scaled = _apply_top_k(scaled, top_ks)
        if top_ps is not None:
            scaled = _apply_top_p(scaled, top_ps)
        probs = F.softmax(scaled, dim=-1)
        if not bool(torch.isfinite(probs).all()):  # pragma: no cover - degenerate logits
            # A row can be wholly non-finite from *legal* parameters alone: a
            # finite ``repetition_penalty`` below ~1e-38 overflows fp32
            # (``positive_logit / penalty == inf``), so ``softmax`` sees
            # ``inf - inf`` and returns NaN for the whole row.  ``nan_to_num``
            # then scrubs it to all zeros and the clamp turns the zero sum into
            # 1e-20, leaving an all-zero row; ``torch.multinomial`` raises
            # "invalid multinomial distribution (sum of probabilities <= 0)"
            # for the WHOLE batch, after ``Scheduler.schedule`` already
            # allocated the step's KV blocks, so the sequence stays running and
            # every later step re-raises: the engine is bricked.
            #
            # A row that cannot normalise must cost one token, not the engine.
            # Fail closed inside the row's own support: mask the finite
            # (admissible) logits and draw uniformly among them, so a banned /
            # top-k / top-p masked id stays out; only a row with no admissible
            # token at all falls back to uniform over the whole vocabulary.
            probs = torch.nan_to_num(probs)
            row_sums = probs.sum(dim=-1, keepdim=True)
            degenerate = ~torch.isfinite(row_sums) | (row_sums <= 0)
            if bool(degenerate.any()):
                support = torch.isfinite(scaled).to(probs.dtype)
                counts = support.sum(dim=-1, keepdim=True)
                uniform = support / counts.clamp_min(1.0)
                empty = counts.squeeze(-1) <= 0
                if bool(empty.any()):
                    # A row with no finite logit at all has no admissible
                    # support; falling back to the whole vocabulary would
                    # resurrect an id a ban deliberately removed (min_tokens
                    # bans eos/stop), so the fallback is uniform over the
                    # *unbanned* ids and only a row whose ban covers the whole
                    # vocabulary may use the whole vocabulary.
                    fallback = torch.full_like(probs, 1.0 / probs.size(-1))
                    if ban_ids is not None:
                        blocked = torch.zeros_like(probs, dtype=torch.bool)
                        blocked[ban_rows, ban_ids] = True
                        allowed = (~blocked).to(probs.dtype)
                        allowed_count = allowed.sum(dim=-1, keepdim=True)
                        fallback = torch.where(
                            allowed_count > 0, allowed / allowed_count.clamp_min(1.0), fallback
                        )
                    uniform = torch.where(empty.unsqueeze(1), fallback, uniform)
                probs = torch.where(degenerate, uniform, probs / row_sums.clamp_min(1e-20))
            else:
                probs = probs / row_sums.clamp_min(1e-20)
        # Static, host-side branch: `seeds is None` is a fact about the argument,
        # never a tensor test, so the unseeded hot path keeps today's exact global
        # stream and pays no sync / graph break.  Only the opt-in seeded path
        # leaves the compiled region (helper is @torch.compiler.disable).
        if seeds is None:
            samples = torch.multinomial(probs, num_samples=1).squeeze(1)
        else:
            samples = _seeded_multinomial(probs, seeds, greedy)
        return torch.where(greedy, greedy_tokens, samples)

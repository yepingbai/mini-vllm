"""Batched scheduler with chunked prefill and preemption.

Same shape as nano-vllm: each engine step is either one batched prefill step
(possibly split into chunks) or one batched decode step. Waiting requests are
admitted while token and block budgets allow; running requests are preempted
(and re-queued for prefill) when the KV cache is exhausted.
"""

from collections import deque

from mini_vllm.config import Config
from mini_vllm.engine.block_manager import BlockManager
from mini_vllm.engine.outputs import StepOutput
from mini_vllm.engine.sequence import Sequence, SequenceStatus

# A chunk-only prefill step may not be followed by another one while a decoder is
# resident: without a bound, a long prompt that arrives mid-run keeps the engine
# in pass 1 for as many steps as the prompt has chunks and the resident decoders
# gain no token at all (measured: 29 consecutive steps at a 900-token head with
# ``max_num_batched_tokens=32``).  The bound is a policy trade-off, exposed on the
# instance so it can be tuned or overridden in tests.
MAX_CONSECUTIVE_PREFILL_ONLY_STEPS = 8


class Scheduler:
    def __init__(self, config: Config):
        self.max_num_seqs = config.max_num_seqs
        self.max_num_batched_tokens = config.max_num_batched_tokens
        self.max_model_len = config.max_model_len
        self.eos = config.eos
        self.block_size = config.kvcache_block_size
        self.block_manager = BlockManager(
            config.num_kvcache_blocks, config.kvcache_block_size, config.enable_prefix_caching
        )
        self.waiting: deque[Sequence] = deque()
        self.running: deque[Sequence] = deque()
        self.num_preemptions = 0
        # Consecutive scheduling passes that admitted only chunked (still
        # WAITING) prefill work and therefore produced no token for anyone.
        self.max_consecutive_prefill_only_steps = MAX_CONSECUTIVE_PREFILL_ONLY_STEPS
        self.num_prefill_only_streak = 0

    # ------------------------------------------------------------------- queues
    def is_finished(self) -> bool:
        return not self.waiting and not self.running

    def add(self, seq: Sequence) -> None:
        """Admit a *new* request; refuse one the scheduler already owns or answered.

        Ownership is one queue slot per sequence: ``waiting`` or ``running``,
        never both and never twice.  ``preempt`` (:216-226), ``_requeue_unaccounted``
        (:201-208) and ``abort`` (:52-57) all detach before re-queueing for exactly
        this reason, so this guard is a no-op at every internal re-queue site; it
        only bites a caller that hands over a sequence that is still resident.
        Such a re-admission is silent today: the sequence is popped twice in one
        step, ``postprocess`` appends two tokens while one KV row per position is
        written, and ``num_cached_tokens`` falls behind ``num_tokens`` by the
        duplicated step.
        """
        if seq in self.waiting or seq in self.running:
            raise RuntimeError(
                f"sequence {seq.seq_id} is already admitted (waiting or running); "
                "Scheduler.add() takes new requests only"
            )
        if seq.status == SequenceStatus.FINISHED:
            # A finished sequence is not resident, so the ownership test above
            # misses it -- but it already has an answer.  Admitting it again
            # re-allocates blocks, sets the status back to RUNNING and generates
            # more tokens after ``finish_reason`` was reported (measured: an
            # aborted request with one completion token ran 63 more steps and
            # ended at 64, and a request finished at max_tokens=3 emitted a
            # fourth).  The answer is final; a retry is a new Sequence.
            raise RuntimeError(
                f"sequence {seq.seq_id} already finished ({seq.finish_reason!r}); "
                "Scheduler.add() takes new requests only"
            )
        self.waiting.append(seq)

    def abort(self, seq: Sequence) -> None:
        """Drop a request without generating anything else."""
        for queue in (self.waiting, self.running):
            try:
                queue.remove(seq)
            except ValueError:
                pass
        if seq.block_table:
            self.block_manager.deallocate(seq)
        seq.status = SequenceStatus.FINISHED
        seq.finish_reason = "abort"

    def stats(self) -> dict:
        return {
            "waiting": len(self.waiting),
            "running": len(self.running),
            "num_kvcache_blocks": self.block_manager.num_total_blocks,
            "num_free_kvcache_blocks": self.block_manager.num_free_blocks,
            "kv_cache_usage": round(self.block_manager.kv_cache_usage, 4),
            "preemptions": self.num_preemptions,
        }

    # --------------------------------------------------------------- scheduling
    def schedule(self) -> tuple[list[Sequence], bool]:
        return self._schedule()

    def _schedule(self) -> tuple[list[Sequence], bool]:
        self._requeue_unaccounted()

        # 0. Fairness guard: a chunk-only prefill pass returns from pass 1 on
        # every step, so a long prompt that keeps being chunked starves every
        # resident decoder for the whole prompt.  Once the limit of such steps
        # has gone by, force a decode pass before continuing.  The guard needs
        # the KV headroom for every resident's next block (summed, not per
        # sequence): decoding a resident that then cannot append would preempt it
        # and make the engine refuse a batch it used to finish.
        if (
            self.running
            and self.waiting
            and self.num_prefill_only_streak >= self.max_consecutive_prefill_only_steps
            and self.block_manager.num_free_blocks
            >= sum(self.block_manager.blocks_needed(seq) for seq in self.running)
        ):
            return self._schedule_decode()

        scheduled_seqs: list[Sequence] = []
        num_batched_tokens = 0

        # 1. prefill: admit waiting requests, filling up the token budget
        # scheduled_seqs is local to this call, so gating on it alone ignores the
        # sequences already resident from earlier decode steps: with requests
        # arriving mid-run the running set grew until the KV pool ran out.
        # num_active charges every sequence this pass touches -- resident ones
        # up front, plus each admission, whether it moved to running or stayed
        # queued as a chunked-prefill head.
        num_active = len(self.running)
        while self.waiting and num_active < self.max_num_seqs:
            seq = self.waiting[0]
            remaining = self.max_num_batched_tokens - num_batched_tokens
            if remaining == 0:
                break
            if not seq.block_table:
                num_cached_blocks = self.block_manager.can_allocate(seq)
                if num_cached_blocks == -1:
                    break
                num_tokens = seq.num_tokens - num_cached_blocks * self.block_size
            else:
                num_tokens = seq.num_tokens - seq.num_cached_tokens
            # Only the head of the queue may be split across steps; otherwise a
            # long prompt would keep slicing in front of shorter ones forever.
            if remaining < num_tokens and scheduled_seqs:
                break
            if not seq.block_table:
                self.block_manager.allocate(seq, num_cached_blocks)
            seq.num_scheduled_tokens = min(num_tokens, remaining)
            num_batched_tokens += seq.num_scheduled_tokens
            if seq.num_cached_tokens + seq.num_scheduled_tokens == seq.num_tokens:
                seq.status = SequenceStatus.RUNNING
                self.waiting.popleft()
                self.running.append(seq)
            num_active += 1
            scheduled_seqs.append(seq)

        if scheduled_seqs:
            # A pass that completes at least one prompt emits a token, so it is
            # real progress for the resident decoders, not a stall.
            if any(
                seq.num_cached_tokens + seq.num_scheduled_tokens == seq.num_tokens
                for seq in scheduled_seqs
            ):
                self.num_prefill_only_streak = 0
            else:
                self.num_prefill_only_streak += 1
            return scheduled_seqs, True

        return self._schedule_decode()

    def _schedule_decode(self) -> tuple[list[Sequence], bool]:
        scheduled_seqs: list[Sequence] = []
        self.num_prefill_only_streak = 0

        # 2. decode: one token per running request
        while self.running and len(scheduled_seqs) < self.max_num_seqs:
            seq = self.running.popleft()
            while not self.block_manager.can_append(seq):
                if self.running:
                    self.preempt(self.running.pop())
                else:
                    self.preempt(seq)
                    break
            else:
                seq.num_scheduled_tokens = 1
                seq.is_prefill = False
                self.block_manager.may_append(seq)
                scheduled_seqs.append(seq)

        if not scheduled_seqs:
            # Reaching this point means the decode pass either preempted every
            # running sequence or ran nothing at all, and the prefill pass admitted
            # nothing -- the pool cannot hold a single sequence.  Retrying the
            # prefill pass cannot help: preemption freed nothing to allocate.
            if self.waiting:
                seq = self.waiting[0]
                raise RuntimeError(
                    "KV cache is too small to run a single sequence: "
                    f"{self.block_manager.num_total_blocks} total blocks x {self.block_size} tokens, "
                    f"sequence {seq.seq_id} needs {seq.num_blocks} blocks "
                    "(raise num_kvcache_blocks or lower max_model_len)"
                )
            raise RuntimeError("scheduler has nothing to run")

        self.running.extendleft(reversed(scheduled_seqs))
        return scheduled_seqs, False

    def _requeue_unaccounted(self) -> None:
        """Send back to ``waiting`` any resident sequence whose step was dropped.

        ``schedule`` hands out work by setting ``num_scheduled_tokens`` and the
        token only becomes cached in ``postprocess``.  A step that never reaches
        ``postprocess`` -- the forward raised, or the caller abandoned it --
        therefore leaves the sequence in ``running`` with a non-zero counter and
        no KV written for it.  The next pass would skip the prefill branch (that
        branch only reads ``waiting``) and decode it one token at a time, so a
        prompt with zero prefilled tokens would be stepped as a decode, no prompt
        block would ever be hashed, and ``num_tokens`` would advance past the KV
        that exists -- poisoning every later ``generate()`` on the same engine.

        Requeueing is the honest repair: the same three mutations ``preempt``
        makes, minus the preemption counter, because nothing was preempted.  It
        costs one re-prefill of a sequence whose output was already lost.
        """
        for seq in [s for s in self.running if s.num_scheduled_tokens]:
            self.running.remove(seq)
            seq.status = SequenceStatus.WAITING
            seq.is_prefill = True
            seq.num_scheduled_tokens = 0
            self.block_manager.deallocate(seq)
            self.waiting.appendleft(seq)
            # The dropped step never produced a token, so it must not count
            # toward the prefill-only streak: the history it was counted in is
            # gone with the KV.  Resetting unconditionally above the loop would
            # disable the guard entirely (measured: 29 -> 29 steps).
            self.num_prefill_only_streak = 0

    def preempt(self, seq: Sequence) -> None:
        # Detach before requeueing: a sequence that is still in ``running`` (or,
        # defensively, already back in ``waiting``) would otherwise be schedulable
        # twice -- the next prefill pass would admit the copy from ``waiting`` and
        # append it to ``running`` again, and one decode step would then run the
        # same sequence twice, writing a token and a KV row that ``postprocess``
        # never accounts.  ``_requeue_unaccounted`` above and ``abort`` below both
        # detach first for the same reason; the two engine call sites hand over a
        # sequence they already popped, so these guards are no-ops there.
        if seq in self.running:
            self.running.remove(seq)
        if seq in self.waiting:
            self.waiting.remove(seq)
        self.num_preemptions += 1
        seq.status = SequenceStatus.WAITING
        seq.is_prefill = True
        self.block_manager.deallocate(seq)
        self.waiting.appendleft(seq)

    # ------------------------------------------------------------- bookkeeping
    def _finish_reason(self, seq: Sequence, token_id: int) -> str | None:
        params = seq.sampling_params
        length_limit = min(params.max_tokens, self.max_model_len - seq.num_prompt_tokens)
        if seq.num_completion_tokens >= length_limit or seq.num_tokens >= self.max_model_len:
            return "length"
        if seq.num_completion_tokens < params.min_tokens:
            return None
        if token_id in params.stop_token_ids:
            return "stop"
        if not params.ignore_eos and token_id == self.eos:
            return "stop"
        return None

    def postprocess(self, seqs: list[Sequence], token_ids: list[int], is_prefill: bool) -> list[StepOutput]:
        """Account for one step's tokens and emit per-sequence progress."""
        outputs: list[StepOutput] = []
        for seq, token_id in zip(seqs, token_ids):
            self.block_manager.hash_blocks(seq)
            seq.num_cached_tokens += seq.num_scheduled_tokens
            seq.num_scheduled_tokens = 0

            # A chunked prefill produced no new token yet.
            if is_prefill and seq.num_cached_tokens < seq.num_tokens:
                outputs.append(StepOutput(seq, None, False, None))
                continue

            seq.append_token(token_id)
            reason = self._finish_reason(seq, token_id)
            if reason is None:
                outputs.append(StepOutput(seq, token_id, False, None))
                continue

            seq.status = SequenceStatus.FINISHED
            seq.finish_reason = reason
            self.block_manager.deallocate(seq)
            try:
                self.running.remove(seq)
            except ValueError:  # already dropped (e.g. aborted)
                pass
            outputs.append(StepOutput(seq, token_id, True, reason))
        return outputs

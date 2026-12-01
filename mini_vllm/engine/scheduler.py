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

    # ------------------------------------------------------------------- queues
    def is_finished(self) -> bool:
        return not self.waiting and not self.running

    def add(self, seq: Sequence) -> None:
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
            return scheduled_seqs, True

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

    def preempt(self, seq: Sequence) -> None:
        self.num_preemptions += 1
        seq.status = SequenceStatus.WAITING
        seq.is_prefill = True
        self.block_manager.deallocate(seq)
        self.waiting.appendleft(seq)

    # ------------------------------------------------------------- bookkeeping
    def _finish_reason(self, seq: Sequence, token_id: int) -> str | None:
        params = seq.sampling_params
        length_limit = min(params.max_tokens, self.max_model_len - seq.num_prompt_tokens)
        at_length = seq.num_completion_tokens >= length_limit
        at_model_len = seq.num_tokens >= self.max_model_len
        # A stop condition that lands on the same token as a length cap is a
        # STOP: that token was emitted and is part of the completion, so the
        # model ended its answer and the cap merely coincided with it.
        # Reporting "length" tells an OpenAI client the text was truncated and
        # invites a retry with a larger max_tokens, duplicating the answer.
        # `min_tokens` keeps its window unchanged (it still suppresses a stop),
        # and both hard caps still override it because they are tested after
        # this block.
        if seq.num_completion_tokens >= params.min_tokens:
            if token_id in params.stop_token_ids:
                return "stop"
            if not params.ignore_eos and token_id == self.eos:
                return "stop"
        if at_length or at_model_len:
            return "length"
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

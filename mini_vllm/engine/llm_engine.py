"""Synchronous engine: request admission, the step loop and offline generation."""

import atexit
from time import perf_counter
from typing import Callable

import torch.multiprocessing as mp
from transformers import AutoTokenizer
from tqdm.auto import tqdm

from mini_vllm.config import Config, token_id_upper_bound
from mini_vllm.engine.model_runner import ModelRunner
from mini_vllm.engine.outputs import StepOutput
from mini_vllm.engine.scheduler import Scheduler
from mini_vllm.engine.sequence import Sequence
from mini_vllm.platform import is_cuda, resolve_device
from mini_vllm.sampling_params import SamplingParams
from mini_vllm.utils.detokenizer import IncrementalDetokenizer


class LLMEngine:
    """Runs one model on one device (or a tensor-parallel group).

    The engine is intentionally not thread safe: exactly one thread may call
    :meth:`step`/:meth:`add_request`. The async server wrapper enforces that by
    owning a dedicated engine thread.

    ``trace`` is an optional per-step callback used by the benchmark harness. It
    receives a dict with ``schedule_ms``/``forward_ms``/``postprocess_ms``,
    ``step_ms``, ``is_prefill``, ``n_seqs`` and ``n_tokens``. Leave it as ``None``
    (the default) for production paths.
    """

    def __init__(self, model: str, trace: Callable[[dict], None] | None = None, **kwargs):
        # Unknown keywords are passed to ``Config`` unfiltered on purpose: its
        # generated ``__init__`` raises ``TypeError`` naming the offending
        # keyword, so a typo such as ``max_model_lne`` fails at construction.
        # An allow-list here would instead drop the typo silently and run the
        # engine on defaults the caller never asked for.
        config = Config(model, **kwargs)
        Sequence.set_block_size(config.kvcache_block_size)
        self.config = config
        self.trace = trace
        seed_everything(config.seed)

        self.tokenizer = AutoTokenizer.from_pretrained(config.model, use_fast=True)
        config.eos = self.tokenizer.eos_token_id

        self.ps: list[mp.Process] = []
        self.events: list = []
        if config.tensor_parallel_size > 1:
            ctx = mp.get_context("spawn")
            for i in range(1, config.tensor_parallel_size):
                event = ctx.Event()
                process = ctx.Process(target=ModelRunner, args=(config, i, event))
                process.start()
                self.ps.append(process)
                self.events.append(event)
        self.model_runner = ModelRunner(config, 0, self.events, tokenizer=self.tokenizer)
        self.scheduler = Scheduler(config)
        self._exited = False
        atexit.register(self.exit)

    # ------------------------------------------------------------------ lifetime
    def exit(self) -> None:
        if self._exited:
            return
        self._exited = True
        self.model_runner.call("exit")
        del self.model_runner
        for process in self.ps:
            process.join()

    # ------------------------------------------------------------------ requests
    def add_request(self, prompt: str | list[int], sampling_params: SamplingParams | None = None) -> Sequence:
        # ``exit()`` (:65-72) is irreversible: it deletes ``self.model_runner``.
        # A request admitted after that can never be served -- ``step()`` charges
        # the KV blocks in ``scheduler.schedule()`` first and only then hits the
        # deleted runner (:151) with a bare ``AttributeError``, and nothing ever
        # deallocates those blocks, so the pool leaks for the process lifetime
        # while ``generate()`` is refused forever by the idle-engine guard.  The
        # flag already exists and is already read by ``exit()`` itself (:66);
        # the admission boundary is the one place that still ignored it.
        if self._exited:
            raise RuntimeError(
                "engine has exited; add_request() admits no new requests "
                "(step() would have no model_runner to run them)"
            )
        if isinstance(prompt, str):
            prompt = self.tokenizer.encode(prompt)
        # The engine must reject over-long prompts itself: the HTTP layer has its
        # own guard, but the scheduler can never place a sequence that does not
        # fit in max_model_len (it would preempt it and then deadlock).
        if len(prompt) >= self.config.max_model_len:
            raise ValueError(
                f"prompt has {len(prompt)} tokens, max_model_len is {self.config.max_model_len}"
            )
        # A token id outside the embedding table is the one prompt defect that
        # cannot be caught where it surfaces: ``F.embedding`` raises inside
        # ``step``'s forward, i.e. *after* ``Scheduler.schedule`` moved the
        # sequence to ``running`` and charged it a KV block, and the admission
        # rollback in ``generate`` wraps only the ``add_request`` loop.  The
        # exception therefore escapes with the sequence stranded, and every
        # later ``generate`` -- including one with a healthy prompt -- re-raises
        # on the same row and leaks one more block, so a single bad id plus a
        # retry loop drains the whole pool.  ``F.embedding``'s legal set is
        # exactly the contiguous interval ``[0, vocab_size)``, so the two
        # extremes decide it exactly, and the last chance to do so is here.
        params = sampling_params or SamplingParams()
        if prompt:
            low, high = min(prompt), max(prompt)
            # The table bound alone is too generous: an id between the tokenizer's
            # vocabulary and the table's row count embeds happily and decodes to
            # ``''``, so the request would succeed with empty text (filed as
            # l200128). A tokenizer that cannot be sized keeps the wider bound.
            vocab_size = token_id_upper_bound(self.config.vocab_size, self.tokenizer)
            if low < 0 or high >= vocab_size:
                raise ValueError(
                    f"prompt token id {low if low < 0 else high} is outside the "
                    f"model vocabulary [0, {vocab_size})"
                )
        # A stop id is never embedded: it is compared against *sampled* ids, and
        # the sampler draws only inside ``[0, vocab_size)``, so an id outside that
        # interval can never fire.  Left unchecked it is not an error but a silent
        # no-op -- the request runs to ``max_tokens`` and answers
        # ``finish_reason='length'`` as if the client had asked for no stop at all
        # -- while the same mistake is already a typed 400 on the HTTP surface
        # (``api_server.py`` ``_refuse_unreachable_stop_ids``).  Refusing it here,
        # with the same bound and wording, keeps one answer for one mistake and
        # happens before any ``Sequence`` exists, so no block is ever charged.
        if params.stop_token_ids:
            vocab_size = token_id_upper_bound(self.config.vocab_size, self.tokenizer)
            for stop_id in params.stop_token_ids:
                if stop_id < 0 or stop_id >= vocab_size:
                    raise ValueError(
                        f"stop token id {stop_id} is outside the model "
                        f"vocabulary [0, {vocab_size})"
                    )
        seq = Sequence(prompt, params)
        self.scheduler.add(seq)
        return seq

    def abort_request(self, seq_id: int) -> None:
        for queue in (self.scheduler.waiting, self.scheduler.running):
            for seq in list(queue):
                if seq.seq_id == seq_id:
                    self.scheduler.abort(seq)
                    return

    def is_finished(self) -> bool:
        return self.scheduler.is_finished()

    def stats(self) -> dict:
        return self.scheduler.stats()

    # ------------------------------------------------------------------ stepping
    def step(self) -> tuple[list[StepOutput], int]:
        trace = self.trace
        start = perf_counter()
        seqs, is_prefill = self.scheduler.schedule()
        after_schedule = perf_counter()
        # > 0: prefill tokens processed, < 0: decode tokens generated
        num_tokens = sum(seq.num_scheduled_tokens for seq in seqs) if is_prefill else -len(seqs)
        token_ids = self.model_runner.call("run", seqs, is_prefill)
        after_forward = perf_counter()
        outputs = self.scheduler.postprocess(seqs, token_ids, is_prefill)
        if trace is not None:
            end = perf_counter()
            trace(
                {
                    "schedule_ms": (after_schedule - start) * 1e3,
                    "forward_ms": (after_forward - after_schedule) * 1e3,
                    "postprocess_ms": (end - after_forward) * 1e3,
                    "step_ms": (end - start) * 1e3,
                    "is_prefill": is_prefill,
                    "n_seqs": len(seqs),
                    "n_tokens": num_tokens,
                }
            )
        return outputs, num_tokens

    # ---------------------------------------------------------------- offline API
    def generate(
        self,
        prompts: list[str] | list[list[int]],
        sampling_params: SamplingParams | list[SamplingParams] | None = None,
        use_tqdm: bool = True,
    ) -> list[dict]:
        """Batch generation, mirroring ``nanovllm.LLM.generate``'s result shape."""
        # ``generate`` drives the whole scheduler, so it must own it: the step
        # loop indexes a per-call detokenizer table by ``seq.seq_id`` (:242) for
        # every output and the failure rollback aborts every resident sequence
        # (:269).  A sequence admitted through ``add_request``/``step`` -- the
        # loop ``AsyncLLMEngine`` and both benchmark harnesses drive -- is
        # therefore co-stepped, killed at the detokenizer lookup with a bare
        # ``KeyError`` and retired with ``finish_reason='abort'`` (measured: a
        # ``max_tokens=8`` request came back after 1 token).  Refuse at the door
        # instead of adopting work this call cannot account for; the sequence's
        # owner keeps stepping it.
        if not self.scheduler.is_finished():
            raise RuntimeError(
                "generate() requires an idle engine: the scheduler still holds "
                f"{len(self.scheduler.waiting) + len(self.scheduler.running)} "
                "request(s) admitted elsewhere; finish or abort them first"
            )
        if sampling_params is None:
            sampling_params = SamplingParams()
        if not isinstance(sampling_params, list):
            sampling_params = [sampling_params] * len(prompts)
        elif len(sampling_params) != len(prompts):
            raise ValueError(
                f"number of prompts ({len(prompts)}) and sampling_params "
                f"({len(sampling_params)}) must match"
            )

        tqdm_kwargs = {"total": len(prompts), "desc": "Generating", "dynamic_ncols": True}
        if use_tqdm:
            pbar = tqdm(**tqdm_kwargs)
        else:
            pbar = tqdm(**tqdm_kwargs, disable=True)

        order: list[int] = []
        detokenizers: dict[int, IncrementalDetokenizer] = {}
        admitted: list[Sequence] = []
        try:
            for prompt, params in zip(prompts, sampling_params):
                seq = self.add_request(prompt, params)
                admitted.append(seq)
                order.append(seq.seq_id)
                detokenizers[seq.seq_id] = IncrementalDetokenizer(
                    self.tokenizer,
                    stop=params.stop,
                    skip_special_tokens=params.skip_special_tokens,
                    min_tokens=params.min_tokens,
                    stop_token_ids=params.stop_token_ids,
                )
        except BaseException:
            # Admission is all-or-nothing.  ``detokenizers`` is per call but the
            # Sequences outlive it: an orphan left in ``scheduler.waiting`` is
            # stepped by the next ``generate()``, which has no detokenizer for it
            # and dies at the ``detokenizers[seq.seq_id]`` lookup below -- and
            # because nothing ever dequeues it, every later call dies the same
            # way.  Roll back through the scheduler's own abort path so a
            # rejected batch leaves the engine exactly as it found it.
            for seq in admitted:
                try:
                    self.scheduler.abort(seq)
                except Exception:  # pragma: no cover - never mask the real error
                    pass
            raise

        results: dict[int, dict] = {}
        prefill_throughput = decode_throughput = 0.0
        try:
            while not self.is_finished():
                start = perf_counter()
                outputs, num_tokens = self.step()
                elapsed = perf_counter() - start
                if num_tokens > 0:
                    prefill_throughput = num_tokens / elapsed
                else:
                    decode_throughput = -num_tokens / elapsed
                pbar.set_postfix(
                    {
                        "Prefill": f"{int(prefill_throughput)}tok/s",
                        "Decode": f"{int(decode_throughput)}tok/s",
                    }
                )
                for output in outputs:
                    seq = output.seq
                    detokenizer = detokenizers[seq.seq_id]
                    if output.token_id is not None:
                        detokenizer.update(seq.completion_token_ids)
                    if detokenizer.finished_by_stop and not output.finished:
                        # A stop string was produced: drop the rest of the request.
                        self.scheduler.abort(seq)
                        output.finished = True
                        output.finish_reason = "stop"
                    if output.finished:
                        detokenizer.finalize(seq.completion_token_ids, output.finish_reason)
                        reason = "stop" if detokenizer.finished_by_stop else (output.finish_reason or "stop")
                        results[seq.seq_id] = {
                            "text": detokenizer.emitted,
                            "token_ids": list(seq.completion_token_ids),
                            "finish_reason": reason,
                            "prompt_token_ids": list(seq.prompt_token_ids),
                        }
                        pbar.update(1)
        except BaseException:
            # A failure inside the stepping loop leaves the sequences it was
            # stepping in ``scheduler.waiting``/``scheduler.running``.  The
            # detokenizer table above is per call, so an orphan would be
            # stepped by the next ``generate()`` and kill *that* call at the
            # ``detokenizers[seq.seq_id]`` lookup -- and because nothing ever
            # dequeues it, every later call would die the same way.  Roll the
            # whole batch back through the scheduler's own abort path, then
            # let the original error through.
            for seq in list(self.scheduler.waiting) + list(self.scheduler.running):
                try:
                    self.scheduler.abort(seq)
                except Exception:  # pragma: no cover - never mask the real error
                    pass
            pbar.close()
            raise
        pbar.close()
        return [results[seq_id] for seq_id in order]


def seed_everything(seed: int) -> None:
    import random

    import numpy as np
    import torch

    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if is_cuda(resolve_device("auto")):
        torch.cuda.manual_seed_all(seed)

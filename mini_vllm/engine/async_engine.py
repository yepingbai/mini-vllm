"""Async engine: one worker thread owns the synchronous engine, requests flow
through thread-safe queues, results come back as ``asyncio`` futures.

This split keeps the engine code simple (no locks, no async in the hot path)
while giving the API server a cancellation-friendly streaming interface.
"""

import asyncio
import logging
import queue
import threading
import uuid
from dataclasses import dataclass

from mini_vllm.engine.llm_engine import LLMEngine
from mini_vllm.engine.outputs import CompletionOutput, RequestOutput, UsageInfo
from mini_vllm.sampling_params import SamplingParams
from mini_vllm.utils.detokenizer import IncrementalDetokenizer

logger = logging.getLogger(__name__)

#: marker pushed on a request queue after the final output
_DONE = None


@dataclass
class _ActiveRequest:
    request_id: str
    prompt: str | list[int]
    params: SamplingParams
    loop: asyncio.AbstractEventLoop | None = None
    queue: asyncio.Queue | None = None
    detokenizer: IncrementalDetokenizer | None = None
    seq: object | None = None
    finished: bool = False


class AsyncLLMEngine:
    """Async facade over :class:`~mini_vllm.engine.llm_engine.LLMEngine`."""

    def __init__(self, model: str, **kwargs):
        self.model_path = model
        self.engine_kwargs = dict(kwargs)
        self._engine: LLMEngine | None = None
        self._ready = threading.Event()
        self._init_error: BaseException | None = None
        self._inbound: queue.Queue = queue.Queue()
        self._control: queue.Queue = queue.Queue()
        self._requests: dict[str, _ActiveRequest] = {}
        self._seq_to_request: dict[int, str] = {}
        self._shutdown = threading.Event()
        self._stats: dict = {"waiting": 0, "running": 0, "kv_cache_usage": 0.0}
        self._totals = {"requests": 0, "prompt_tokens": 0, "generation_tokens": 0}

        self._thread = threading.Thread(target=self._engine_loop, name="mini-vllm-engine", daemon=True)
        self._thread.start()
        self._ready.wait()
        if self._init_error is not None:
            raise RuntimeError("failed to initialize the engine") from self._init_error

    # ------------------------------------------------------------------ helpers
    @property
    def engine(self) -> LLMEngine:
        assert self._engine is not None, "engine is not initialized"
        return self._engine

    @property
    def config(self):
        """Resolved engine config (valid once ``__init__`` returned)."""
        return self.engine.config

    @property
    def tokenizer(self):
        """Tokenizer owned by the engine thread; do not call from other threads."""
        return self.engine.tokenizer

    def stats(self) -> dict:
        return {**self._stats, **self._totals, "active_requests": len(self._requests)}

    def _emit(self, state: _ActiveRequest, item) -> None:
        """Hand a result to the awaiting coroutine (engine thread -> loop thread)."""
        if state.queue is None or state.loop is None:
            return
        try:
            state.loop.call_soon_threadsafe(state.queue.put_nowait, item)
        except RuntimeError:  # loop already closed
            pass

    # -------------------------------------------------------------- public API
    async def generate(
        self,
        prompt: str | list[int],
        sampling_params: SamplingParams | None = None,
        request_id: str | None = None,
    ):
        """Yield :class:`RequestOutput` objects until the request finishes."""
        request_id = request_id or f"req-{uuid.uuid4().hex}"
        state = _ActiveRequest(
            request_id=request_id,
            prompt=prompt,
            params=sampling_params or SamplingParams(),
            loop=asyncio.get_running_loop(),
            queue=asyncio.Queue(),
        )
        self._requests[request_id] = state
        self._inbound.put(state)
        try:
            while True:
                item = await state.queue.get()
                if item is _DONE:
                    return
                if isinstance(item, BaseException):
                    raise item
                yield item
                if item.finished:
                    return
        finally:
            if not state.finished:
                # The client disconnected or stopped iterating.
                self._control.put(("abort", request_id))
            self._requests.pop(request_id, None)

    async def abort(self, request_id: str) -> None:
        self._control.put(("abort", request_id))

    async def shutdown(self) -> None:
        self._control.put(("shutdown", None))
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._thread.join, 30.0)

    # ----------------------------------------------------------- worker thread
    def _engine_loop(self) -> None:
        try:
            self._engine = LLMEngine(self.model_path, **self.engine_kwargs)
        except BaseException as exc:  # pragma: no cover - startup failure
            logger.exception("engine initialization failed")
            self._init_error = exc
            self._ready.set()
            return
        self._ready.set()

        try:
            while not self._shutdown.is_set():
                self._drain_control()
                if self._shutdown.is_set():
                    break
                self._drain_requests()
                if self._engine.is_finished():
                    # Idle: block briefly for the next request instead of spinning.
                    try:
                        state = self._inbound.get(timeout=0.02)
                    except queue.Empty:
                        continue
                    self._submit(state)
                    continue
                outputs, _ = self._engine.step()
                self._process(outputs)
                self._refresh_stats()
        except BaseException:  # pragma: no cover - crash inside the step loop
            logger.exception("engine step loop crashed")
        finally:
            self._abort_all("abort")
            try:
                self._engine.exit()
            except Exception:  # pragma: no cover
                logger.exception("engine shutdown failed")

    def _drain_requests(self) -> None:
        while True:
            try:
                state = self._inbound.get_nowait()
            except queue.Empty:
                return
            self._submit(state)

    def _submit(self, state: _ActiveRequest) -> None:
        if state.finished:
            return
        try:
            seq = self.engine.add_request(state.prompt, state.params)
        except BaseException as exc:  # e.g. an empty prompt
            state.finished = True
            self._emit(state, exc)
            self._emit(state, _DONE)
            self._requests.pop(state.request_id, None)
            return
        state.seq = seq
        state.detokenizer = IncrementalDetokenizer(
            self.engine.tokenizer,
            stop=state.params.stop,
            skip_special_tokens=state.params.skip_special_tokens,
        )
        self._seq_to_request[seq.seq_id] = state.request_id
        self._totals["requests"] += 1

    def _drain_control(self) -> None:
        while True:
            try:
                action, request_id = self._control.get_nowait()
            except queue.Empty:
                return
            if action == "shutdown":
                self._shutdown.set()
            elif action == "abort" and request_id is not None:
                self._abort_request(request_id)

    def _abort_request(self, request_id: str) -> None:
        state = self._requests.get(request_id)
        if state is None or state.finished:
            return
        if state.seq is not None:
            self.engine.abort_request(state.seq.seq_id)
        self._finish(state, "abort")

    def _abort_all(self, reason: str) -> None:
        for state in list(self._requests.values()):
            if not state.finished:
                self._finish(state, reason)

    def _refresh_stats(self) -> None:
        stats = self.engine.stats()
        self._stats.update(
            waiting=stats["waiting"],
            running=stats["running"],
            kv_cache_usage=stats["kv_cache_usage"],
            num_kvcache_blocks=stats["num_kvcache_blocks"],
            num_free_kvcache_blocks=stats["num_free_kvcache_blocks"],
        )

    def _finish(self, state: _ActiveRequest, reason: str) -> None:
        """Close a request without going through the step loop (abort/error)."""
        detokenizer, seq = state.detokenizer, state.seq
        if detokenizer is not None and seq is not None:
            detokenizer.finalize(seq.completion_token_ids)
            text = detokenizer.emitted
            token_ids = list(seq.completion_token_ids)
            prompt_token_ids = list(seq.prompt_token_ids)
            usage = self._usage(seq)
        else:  # pragma: no cover - only for requests aborted before admission
            text, token_ids, prompt_token_ids, usage = "", [], [], UsageInfo()
        state.finished = True
        self._emit(
            state,
            RequestOutput(
                request_id=state.request_id,
                prompt=state.prompt,
                prompt_token_ids=prompt_token_ids,
                outputs=[CompletionOutput(index=0, text=text, token_ids=token_ids, finish_reason=reason)],
                finished=True,
                usage=usage,
            ),
        )
        self._emit(state, _DONE)
        if seq is not None:
            self._seq_to_request.pop(seq.seq_id, None)
        self._requests.pop(state.request_id, None)

    def _process(self, outputs) -> None:
        for output in outputs:
            seq = output.seq
            request_id = self._seq_to_request.get(seq.seq_id)
            state = self._requests.get(request_id) if request_id else None
            if state is None or state.finished:
                continue
            detokenizer = state.detokenizer
            assert detokenizer is not None
            delta = detokenizer.update(seq.completion_token_ids) if output.token_id is not None else ""

            # A stop string may appear before the engine's own stop condition.
            if detokenizer.finished_by_stop and not output.finished:
                self.engine.abort_request(seq.seq_id)
                output.finished = True
                output.finish_reason = "stop"

            if not output.finished:
                self._emit(
                    state,
                    RequestOutput(
                        request_id=state.request_id,
                        prompt=state.prompt,
                        prompt_token_ids=list(seq.prompt_token_ids),
                        outputs=[
                            CompletionOutput(
                                index=0,
                                text=detokenizer.emitted,
                                token_ids=list(seq.completion_token_ids),
                                delta=delta,
                            )
                        ],
                        finished=False,
                        usage=self._usage(seq),
                    ),
                )
                continue

            delta += detokenizer.finalize(seq.completion_token_ids)
            reason = "stop" if detokenizer.finished_by_stop else (output.finish_reason or "stop")
            usage = self._usage(seq)
            self._totals["prompt_tokens"] += usage.prompt_tokens
            self._totals["generation_tokens"] += usage.completion_tokens
            state.finished = True
            self._emit(
                state,
                RequestOutput(
                    request_id=state.request_id,
                    prompt=state.prompt,
                    prompt_token_ids=list(seq.prompt_token_ids),
                    outputs=[
                        CompletionOutput(
                            index=0,
                            text=detokenizer.emitted,
                            token_ids=list(seq.completion_token_ids),
                            finish_reason=reason,
                            delta=delta,
                        )
                    ],
                    finished=True,
                    usage=usage,
                ),
            )
            self._emit(state, _DONE)
            self._seq_to_request.pop(seq.seq_id, None)
            self._requests.pop(state.request_id, None)

    @staticmethod
    def _usage(seq) -> UsageInfo:
        prompt_tokens = seq.num_prompt_tokens
        completion_tokens = seq.num_completion_tokens
        return UsageInfo(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        )

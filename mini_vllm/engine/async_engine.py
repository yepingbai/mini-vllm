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
    #: set on the loop thread when the client stops iterating; the worker must
    #: then close the request instead of admitting a Sequence for it
    cancelled: bool = False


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

        #: set when the worker thread dies; every later call fails instead of hanging
        self._fatal: BaseException | None = None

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

    # ----------------------------------------------------------- liveness
    @property
    def fatal_error(self) -> BaseException | None:
        """The exception that killed the worker thread, or ``None``."""
        return self._fatal

    def is_fatal(self) -> bool:
        """True once the worker thread has died; no request can be served after."""
        return self._fatal is not None

    def _fatal_runtime_error(self) -> RuntimeError:
        """One shape for every fatal report: a RuntimeError chained to the cause.

        The original exception is kept as ``__cause__`` for logs, but it is never
        handed to callers directly: an internal ``ValueError`` escaping the step
        loop would otherwise be misread as a bad request further up the stack.
        """
        err = RuntimeError(f"engine is in a fatal state: {self._fatal}")
        err.__cause__ = self._fatal
        return err

    def _raise_if_fatal(self) -> None:
        """Refuse new work instead of queueing it for a thread that is gone."""
        if self._fatal is not None:
            raise self._fatal_runtime_error()

    def _raise_if_closed(self) -> None:
        """Refuse new work once the engine has been shut down.

        A clean shutdown is not a failure, so this cannot reuse ``_fatal``
        (``tests/test_async_engine.py`` pins that a stopped engine is not
        fatal).  But it is just as final: the worker thread has left its loop,
        so a request queued now would never be dequeued and ``generate`` would
        await an empty queue forever.
        """
        self._raise_if_fatal()
        if self._shutdown.is_set():
            raise RuntimeError("engine has been shut down")

    def _claim(self, state: _ActiveRequest) -> None:
        """Reserve ``state.request_id`` for this request, or refuse the caller.

        ``dict.setdefault`` is a single C-level operation, so two ``generate``
        calls racing on the same id cannot both win.  The loser must leave the
        slot alone: it belongs to the request already in flight.  Overwriting it
        (the previous behaviour) orphaned that request -- its sequence kept
        decoding with nobody owning it, and ``_process`` resolved the sequence id
        back to the *new* state, which is how one request's tokens could be
        detokenized into another request's output stream.

        A ``request_id`` is reserved from claim until the worker drops the state
        after the terminal output, so reusing an id after completion is fine.
        """
        if self._requests.setdefault(state.request_id, state) is not state:
            # Refused before anything is enqueued; never pop, the slot is not ours.
            state.finished = True
            raise ValueError(f"request_id {state.request_id!r} is already in flight")

    def _release_seq(self, state: _ActiveRequest) -> None:
        """Return the state's Sequence to the scheduler on a teardown path.

        ``_finish`` retires the *bookkeeping* -- detokenizer, totals, the
        ``_requests`` claim -- but not the Sequence itself, so a request retired
        outside the step loop used to stay in ``scheduler.running`` with its
        ``block_table`` still charged: ``63 free of 64, running=1`` after a clean
        shutdown and ``62 free of 64, running=1`` after a fatal step, with
        ``scheduler.is_finished()`` false for the rest of the process.  A later
        ``LLMEngine.generate`` then refuses with "requires an idle engine"
        instead of "engine has been shut down", because the leaked sequence
        makes the scheduler look busy.

        ``_fail_with`` (:164) already does this; the two paths below did not.
        ``LLMEngine.abort_request`` -> ``Scheduler.abort`` is idempotent and
        tolerates an already-retired Sequence (no queue slot, empty
        ``block_table``), so calling it here is safe on every teardown path.
        """
        if state.seq is not None and self._engine is not None:
            self._engine.abort_request(state.seq.seq_id)

    def _fail(self, state: _ActiveRequest) -> None:
        """Hand the fatal error to one waiting request so it raises instead of hanging."""
        if state.finished:
            return
        state.finished = True
        self._release_seq(state)
        if state.seq is not None:
            self._seq_to_request.pop(state.seq.seq_id, None)
        self._requests.pop(state.request_id, None)
        self._emit(state, self._fatal_runtime_error())
        self._emit(state, _DONE)

    def _fail_with(self, state: _ActiveRequest, seq, exc: BaseException) -> None:
        """Retire one request with ``exc`` and release its sequence.

        Unlike :meth:`_fail` this does not need an engine-wide fatal error, so it
        can bound a single bad request without touching the rest of the batch.
        """
        if state.finished:
            return
        state.finished = True
        self.engine.abort_request(seq.seq_id)
        self._seq_to_request.pop(seq.seq_id, None)
        self._requests.pop(state.request_id, None)
        self._emit(state, exc)
        self._emit(state, _DONE)

    def _fail_pending(self) -> None:
        """Fail every request nobody will ever step: queued ones and live ones."""
        exc = self._fatal
        if exc is None:
            return
        while True:
            try:
                state = self._inbound.get_nowait()
            except queue.Empty:
                break
            self._fail(state)
        for state in list(self._requests.values()):
            try:
                self._fail(state)
            except BaseException:  # one bad request must not strand the rest
                logger.exception("failed to fail request %s", state.request_id)
                state.finished = True
                self._requests.pop(state.request_id, None)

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
        self._raise_if_closed()
        request_id = request_id or f"req-{uuid.uuid4().hex}"
        state = _ActiveRequest(
            request_id=request_id,
            prompt=prompt,
            params=sampling_params or SamplingParams(),
            loop=asyncio.get_running_loop(),
            queue=asyncio.Queue(),
        )
        self._claim(state)
        self._inbound.put(state)
        if self._fatal is not None:
            # The thread died between the check above and the enqueue; nothing
            # will ever dequeue this request, so close it right here.
            self._fail_pending()
        elif self._shutdown.is_set():
            # Same race on the clean-shutdown path.  ``_fail_pending`` is a
            # deliberate no-op without a fatal error, so undo our own
            # bookkeeping and refuse *before* entering the ``try`` below -- its
            # ``finally`` would otherwise queue an abort nobody is left to
            # drain.  The identity check keeps a duplicate request_id from
            # evicting the request that legitimately owns the slot.
            state.finished = True
            if self._requests.get(request_id) is state:
                self._requests.pop(request_id, None)
            raise RuntimeError("engine has been shut down")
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
            # Tell the worker the client is gone.  The queue message alone is not
            # enough: if it lands between the worker's last ``_drain_control`` and
            # ``_submit``'s guard, the abandoned request is admitted anyway.
            state.cancelled = True
            if not state.finished:
                # The client disconnected or stopped iterating.  The engine
                # thread owns ``state`` from here on: ``_abort_request`` looks it
                # up by id, so popping it here would turn the abort into a silent
                # no-op and leave the sequence decoding to max_tokens.
                self._control.put(("abort", request_id))

    async def abort(self, request_id: str) -> None:
        self._raise_if_fatal()
        self._control.put(("abort", request_id))

    async def shutdown(self) -> None:
        # Close the door *before* handing the message to the worker.  The event
        # used to be set only by the worker, in ``_drain_control``, so between
        # this call and that drain the facade still admitted requests: the
        # caller passed ``_raise_if_closed``, claimed its slot, enqueued, and
        # then the worker either served it after shutdown had begun or resolved
        # it as an abort the client never asked for.  Setting it here makes the
        # refusal happen at admission, on this thread, with no window at all.
        self._shutdown.set()
        self._control.put(("shutdown", None))
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._thread.join, 30.0)
        # The worker can now leave its loop on the event alone, before it ever
        # drains the message that told it to.  Nothing is left to read it, and
        # an undrained control queue is exactly what the shutdown test forbids
        # (it would grow with every abandoned request), so empty it here.
        while True:
            try:
                self._control.get_nowait()
            except queue.Empty:
                break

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
        except BaseException as exc:  # pragma: no cover - crash inside the step loop
            logger.exception("engine step loop crashed")
            self._fatal = exc
        finally:
            if self._fatal is None and not self._shutdown.is_set():
                # The loop only ends on shutdown or on a crash; anything else
                # means the thread is gone and the facade must stop pretending.
                self._fatal = RuntimeError("engine step thread exited unexpectedly")
            self._fail_pending()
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
        if state.cancelled:
            # The client left before admission: no Sequence exists, so close the
            # bookkeeping instead of spending a scheduler slot and a KV block.
            self._finish(state, "abort")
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
        if state.cancelled:
            # The client left while add_request was running. The contract is that
            # an abandoned request is never stepped, so drop the Sequence here
            # instead of waiting for the next control drain: that drain arrives
            # after the scheduler has already batched and decoded it once.
            self.engine.abort_request(seq.seq_id)
            self._finish(state, "abort")
            return
        state.detokenizer = IncrementalDetokenizer(
            self.engine.tokenizer,
            stop=state.params.stop,
            skip_special_tokens=state.params.skip_special_tokens,
            min_tokens=state.params.min_tokens,
            stop_token_ids=state.params.stop_token_ids,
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
                # ``_finish`` below only closes the books; the Sequence has to
                # go back through the scheduler or its KV blocks stay charged.
                self._release_seq(state)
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
            detokenizer.finalize(seq.completion_token_ids, reason)
            text = detokenizer.emitted
            token_ids = list(seq.completion_token_ids)
            prompt_token_ids = list(seq.prompt_token_ids)
            usage = self._usage(seq)
        else:  # a request aborted before it was ever admitted
            text, token_ids, prompt_token_ids, usage = "", [], [], UsageInfo()
        # The terminal chunk below tells the client what this request consumed, so
        # the engine's own totals must move by the same amount.  ``_process`` bills
        # only its normal-completion branch, and this path never reaches it: an
        # aborted request was counted in ``requests`` (``_submit``) and in the
        # client's ``usage`` while contributing 0 to ``prompt_tokens`` /
        # ``generation_tokens`` -- i.e. ``stats()`` and ``GET /metrics``
        # under-reported every abort for the life of the process.
        self._totals["prompt_tokens"] += usage.prompt_tokens
        self._totals["generation_tokens"] += usage.completion_tokens
        state.finished = True
        # Drop the claim *before* the terminal output becomes visible, the way
        # ``_fail``/``_fail_with`` already do: ``_emit`` is
        # ``call_soon_threadsafe``, so the client can see "finished" and reuse
        # this ``request_id`` while the worker is still between the two lines.
        # ``_claim`` promises that reuse is safe, so the reservation must end no
        # later than the hand-over.
        if seq is not None:
            self._seq_to_request.pop(seq.seq_id, None)
        self._requests.pop(state.request_id, None)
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

    def _process(self, outputs) -> None:
        for output in outputs:
            seq = output.seq
            request_id = self._seq_to_request.get(seq.seq_id)
            state = self._requests.get(request_id) if request_id else None
            if state is None or state.finished:
                continue
            detokenizer = state.detokenizer
            if detokenizer is None:
                # Unreachable while ``_claim`` keeps one live state per id
                # (``_submit`` binds ``seq`` and ``detokenizer`` together on this
                # very thread).  Kept as a *per-request* failure so a future
                # bookkeeping bug bounds itself to one caller: as an assert it
                # killed the worker thread, stranding every other request and
                # leaking the aborted sequence's KV block.
                self._fail_with(state, seq, RuntimeError(f"request {state.request_id!r} has no detokenizer"))
                continue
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

            delta += detokenizer.finalize(seq.completion_token_ids, output.finish_reason)
            reason = "stop" if detokenizer.finished_by_stop else (output.finish_reason or "stop")
            usage = self._usage(seq)
            self._totals["prompt_tokens"] += usage.prompt_tokens
            self._totals["generation_tokens"] += usage.completion_tokens
            state.finished = True
            # Same ordering as ``_finish``: release before the hand-over, so a
            # client that reuses the id at "finished" is not refused.
            self._seq_to_request.pop(seq.seq_id, None)
            self._requests.pop(state.request_id, None)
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

    @staticmethod
    def _usage(seq) -> UsageInfo:
        prompt_tokens = seq.num_prompt_tokens
        completion_tokens = seq.num_completion_tokens
        return UsageInfo(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        )

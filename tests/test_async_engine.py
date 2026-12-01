"""Liveness of the async facade: a dead step thread must fail, never hang.

The worker thread owns the synchronous engine.  Before this file existed a
single uncaught exception inside ``LLMEngine.step`` killed that thread while
every later ``generate()`` happily queued a request into a queue nobody drained
and then awaited a future nobody would ever resolve -- the server looked alive
and every client hung forever.  These tests pin the fail-fast contract.
"""

import asyncio
import threading

import pytest

from mini_vllm import AsyncLLMEngine
from mini_vllm.sampling_params import SamplingParams

pytestmark = pytest.mark.usefixtures("tiny_model")

TIMEOUT = 20.0


def make_engine(tiny_model, **overrides):
    kwargs = dict(
        device="cpu",
        dtype="float32",
        max_model_len=128,
        max_num_seqs=4,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )
    kwargs.update(overrides)
    return AsyncLLMEngine(tiny_model, **kwargs)


def crash_engine(engine, message="boom"):
    """Make the next engine step raise, as an unrecoverable kernel bug would."""

    def explode():
        raise ValueError(message)

    engine.engine.step = explode


async def collect(engine, prompt="w3 w4", **params):
    """Drain one generate() call to completion."""
    out = []
    async for chunk in engine.generate(prompt, SamplingParams(**params)):
        out.append(chunk)
    return out


async def wait_for_fatal(engine, expected, deadline=5.0):
    """Poll until the worker thread has recorded its fatal error."""
    step = 0.01
    waited = 0.0
    while waited < deadline:
        if engine.is_fatal():
            assert expected in str(engine.fatal_error)
            return
        await asyncio.sleep(step)
        waited += step
    raise AssertionError("the engine never recorded a fatal error")


def test_step_crash_makes_later_generate_raise(tiny_model):
    engine = make_engine(tiny_model)
    try:
        crash_engine(engine)

        async def scenario():
            # The request that triggers the crash must raise, not hang.
            with pytest.raises(RuntimeError) as caught:
                await asyncio.wait_for(collect(engine, max_tokens=4), TIMEOUT)
            assert "boom" in str(caught.value)
            await wait_for_fatal(engine, "boom")

            # Every later request fails immediately instead of queueing forever.
            with pytest.raises(RuntimeError) as later:
                await asyncio.wait_for(collect(engine, max_tokens=4), TIMEOUT)
            assert "boom" in str(later.value)

        asyncio.run(scenario())
    finally:
        asyncio.run(engine.shutdown())


def test_inflight_request_gets_error_on_crash(tiny_model):
    """A request already streaming when the thread dies is failed, not stranded."""
    engine = make_engine(tiny_model)
    try:
        async def scenario():
            # ignore_eos keeps it streaming so the crash lands mid-request.
            stream = engine.generate("w3 w4 w5", SamplingParams(max_tokens=64, ignore_eos=True))
            first = await asyncio.wait_for(stream.__anext__(), TIMEOUT)
            assert first.outputs[0].text is not None
            crash_engine(engine)
            with pytest.raises(RuntimeError) as caught:
                async for _ in stream:
                    pass
            assert "boom" in str(caught.value)
            await wait_for_fatal(engine, "boom")

        asyncio.run(scenario())
    finally:
        asyncio.run(engine.shutdown())


def test_abort_after_crash_raises(tiny_model):
    engine = make_engine(tiny_model)
    try:
        crash_engine(engine)

        async def scenario():
            with pytest.raises(RuntimeError):
                await asyncio.wait_for(collect(engine, max_tokens=4), TIMEOUT)
            await wait_for_fatal(engine, "boom")
            with pytest.raises(RuntimeError) as caught:
                await engine.abort("req-does-not-exist")
            assert "boom" in str(caught.value)

        asyncio.run(scenario())
    finally:
        asyncio.run(engine.shutdown())


def test_clean_shutdown_is_not_fatal(tiny_model):
    engine = make_engine(tiny_model)

    async def scenario():
        out = await asyncio.wait_for(collect(engine, max_tokens=2), TIMEOUT)
        assert out
        await asyncio.wait_for(engine.shutdown(), TIMEOUT)
        assert engine.is_fatal() is False
        assert engine.fatal_error is None
        assert engine.engine._exited is True

    asyncio.run(scenario())


def test_generate_after_shutdown_raises_instead_of_hanging(tiny_model):
    """A stopped engine must refuse work; queueing it meant waiting forever.

    ``shutdown`` is a clean stop, not a crash, so ``_fatal`` stays ``None`` and
    the old fatal-only guard let the request through: it was appended to
    ``_requests``, pushed on a queue whose only consumer had already left its
    loop, and then awaited with no timeout.  Over HTTP that surfaced as a
    generic ``asyncio.TimeoutError`` with the request still counted as active.
    """
    engine = make_engine(tiny_model)

    async def scenario():
        out = await asyncio.wait_for(collect(engine, max_tokens=2), TIMEOUT)
        assert out[-1].finished is True
        await asyncio.wait_for(engine.shutdown(), TIMEOUT)
        assert engine.is_fatal() is False
        # Short deadline on purpose: pre-fix this hangs here instead of raising.
        with pytest.raises(RuntimeError, match="shut down"):
            await asyncio.wait_for(collect(engine, max_tokens=2), 5.0)
        assert engine.is_fatal() is False
        assert engine._requests == {}
        assert engine.stats()["active_requests"] == 0

    asyncio.run(scenario())


def test_shutdown_landing_after_the_entry_check_is_also_refused(tiny_model):
    """The guard has to run after the enqueue, not only at the front door.

    A shutdown can land between the entry check and ``self._inbound.put``.  The
    request is then already in ``_requests`` when the worker leaves its loop,
    so the post-enqueue arm must undo that bookkeeping itself: ``_fail_pending``
    returns immediately without a fatal error (a clean stop is not a failure).
    The entry guard is stubbed out so only that arm can save the request here.
    """
    engine = make_engine(tiny_model)

    async def scenario():
        await asyncio.wait_for(collect(engine, max_tokens=2), TIMEOUT)
        await asyncio.wait_for(engine.shutdown(), TIMEOUT)
        engine._raise_if_closed = lambda: None  # pretend the entry check won
        with pytest.raises(RuntimeError, match="shut down"):
            await asyncio.wait_for(collect(engine, max_tokens=2), 5.0)
        assert engine._requests == {}
        assert engine.stats()["active_requests"] == 0
        # Nothing was queued for a thread that is gone; an abort left on the
        # control queue would be drained by nobody and would grow without bound.
        assert engine._control.empty() is True

    asyncio.run(scenario())


def test_request_error_is_not_fatal(tiny_model):
    """A rejected prompt is a per-request error and must leave the engine usable."""
    engine = make_engine(tiny_model)
    try:
        async def scenario():
            too_long = "w3 " * 200
            with pytest.raises(ValueError):
                await asyncio.wait_for(collect(engine, too_long, max_tokens=2), TIMEOUT)
            assert engine.is_fatal() is False
            out = await asyncio.wait_for(collect(engine, max_tokens=2), TIMEOUT)
            assert out[-1].finished is True

        asyncio.run(scenario())
    finally:
        asyncio.run(engine.shutdown())


async def wait_idle(engine, deadline=5.0):
    """Poll until the worker thread has no live sequence left."""
    step = 0.01
    waited = 0.0
    while waited < deadline:
        if engine.engine.is_finished():
            return
        await asyncio.sleep(step)
        waited += step
    raise AssertionError("the engine never went idle")


def test_client_disconnect_aborts_sequence(tiny_model):
    """A dropped stream must abort its sequence, not let it run to max_tokens.

    ``generate``'s finally used to pop the ``_ActiveRequest`` right after
    queueing ``("abort", request_id)``, so the engine thread's ``_abort_request``
    found no state and returned -- the sequence kept decoding to the cap while
    holding its KV blocks, and ``_seq_to_request`` never dropped the entry.
    """
    from mini_vllm.engine.sequence import SequenceStatus

    engine = make_engine(tiny_model)
    try:
        async def scenario():
            stream = engine.generate("w3 w4 w5", SamplingParams(max_tokens=64, ignore_eos=True), "disc-1")
            await asyncio.wait_for(stream.__anext__(), TIMEOUT)
            for _ in range(500):
                if "disc-1" in engine._requests:
                    break
                await asyncio.sleep(0.01)
            seq = engine._requests["disc-1"].seq
            await stream.aclose()
            await asyncio.wait_for(wait_idle(engine), TIMEOUT)

            assert seq.num_completion_tokens < 64
            assert seq.status is SequenceStatus.FINISHED
            assert seq.finish_reason == "abort"
            assert engine._requests == {}
            assert engine._seq_to_request == {}

        asyncio.run(scenario())
    finally:
        asyncio.run(engine.shutdown())


def test_disconnect_before_admission_is_not_run(tiny_model):
    """Cancelling a request still sitting in the inbound queue must not run it."""
    import threading

    engine = make_engine(tiny_model)
    gate = threading.Event()
    real_step = engine.engine.step

    def stalled_step():
        gate.wait(10.0)
        return real_step()

    engine.engine.step = stalled_step
    try:
        async def scenario():
            blocker = asyncio.ensure_future(engine.generate("w3 w4", SamplingParams(max_tokens=8, ignore_eos=True), "blocker").__anext__())
            await asyncio.sleep(0.2)  # blocker admitted, engine thread parked in step()

            stream = engine.generate("w5 w6", SamplingParams(max_tokens=32, ignore_eos=True), "early-1")
            task = asyncio.ensure_future(stream.__anext__())
            await asyncio.sleep(0.1)  # early-1 registered but not yet submitted
            assert "early-1" in engine._requests
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

            gate.set()
            await asyncio.wait_for(wait_idle(engine), TIMEOUT)
            await asyncio.sleep(0.1)

            assert engine._requests == {}
            assert engine._seq_to_request == {}
            assert len(engine.engine.scheduler.waiting) == 0
            assert len(engine.engine.scheduler.running) == 0
            blocker.cancel()
            try:
                await blocker
            except (asyncio.CancelledError, StopAsyncIteration):
                pass

        asyncio.run(scenario())
    finally:
        gate.set()
        asyncio.run(engine.shutdown())


# ---------------------------------------------------------------------------
# Request lifecycle: a client disconnect must abort the sequence it abandoned.
#
# Later, the same pop made the *pre-admission* close unobservable: if the abort
# message lands after the worker's last ``_drain_control`` and before
# ``_submit``'s guard, a Sequence is built for a request whose client is gone,
# and on a busy engine it is batched and decoded for one step before the next
# drain aborts it.  Everything below freezes the worker at a call site with a
# threading.Event, so each interleaving is produced rather than hoped for.
# ---------------------------------------------------------------------------
PROMPT = "w3 w4 w5"


class _Gate:
    """Freeze the worker at one call site until the test releases it."""

    def __init__(self, real, predicate):
        self._real = real
        self._predicate = predicate
        self.entered = threading.Event()
        self.release = threading.Event()
        self.left = threading.Event()

    def __call__(self, *args, **kwargs):
        if not self._predicate(*args, **kwargs):
            return self._real(*args, **kwargs)
        self.entered.set()
        assert self.release.wait(10.0), "the gate was never released"
        try:
            return self._real(*args, **kwargs)
        finally:
            self.left.set()


def arm_drain_probe(engine):
    """Publish an event after every completed ``_drain_control`` pass."""
    real = engine._drain_control
    event = threading.Event()

    def drain_and_signal():
        real()
        event.set()

    engine._drain_control = drain_and_signal
    return event


def record_aborts(engine):
    """Record the seq ids the facade asks the engine to abort."""
    calls = []
    real = engine.engine.abort_request

    def recording(seq_id):
        calls.append(seq_id)
        real(seq_id)

    engine.engine.abort_request = recording
    return calls


async def wait_event(event, what, timeout=10.0):
    loop = asyncio.get_running_loop()
    ok = await asyncio.wait_for(loop.run_in_executor(None, event.wait, timeout), timeout + 1.0)
    assert ok, f"the worker never {what}"


async def close_after_admission(engine, calls, request_id="close-after-admission"):
    """Client leaves while its sequence is decoding: it must be aborted."""
    drained = arm_drain_probe(engine)
    gate = _Gate(engine.engine.step, lambda: True)
    engine.engine.step = gate
    try:
        stream = engine.generate(PROMPT, SamplingParams(max_tokens=64, ignore_eos=True), request_id)
        task = asyncio.ensure_future(stream.__anext__())
        await wait_event(gate.entered, "entered step()")

        state = engine._requests[request_id]
        assert state.seq is not None, "the request should be decoding here"
        seq = state.seq

        task.cancel()                  # the SSE task dies -> generate()'s finally runs
        try:
            await task
        except asyncio.CancelledError:
            pass
        drained.clear()                # the worker is inside step(); it cannot drain
        gate.release.set()
        await wait_event(gate.left, "left step()")
        await wait_event(drained, "drained the abort")

        assert calls == [seq.seq_id], f"the sequence was never aborted (calls={calls})"
        assert request_id not in engine._requests
        assert request_id not in engine._seq_to_request.values()
        assert seq.finish_reason == "abort", f"finish_reason={seq.finish_reason!r}"
        assert seq.num_completion_tokens < 64, "the abandoned sequence ran on to max_tokens"
        scheduler = engine.engine.scheduler.stats()
        assert scheduler["num_free_kvcache_blocks"] == scheduler["num_kvcache_blocks"], (
            "the aborted sequence never returned its KV blocks"
        )
        return seq
    finally:
        engine.engine.step = gate._real


async def close_before_admission(engine, request_id, expected_requests):
    """Client leaves inside the ``_submit`` window: nothing may be admitted.

    ``expected_requests`` is the admission count that must not grow: 0 when the
    engine is idle, 1 when a blocker is already decoding.
    """
    drained = arm_drain_probe(engine)
    gate = _Gate(engine._submit, lambda state: state.request_id == request_id)
    engine._submit = gate
    try:
        stream = engine.generate(PROMPT, SamplingParams(max_tokens=64, ignore_eos=True), request_id)
        task = asyncio.ensure_future(stream.__anext__())
        await wait_event(gate.entered, f"reached _submit for {request_id}")

        state = engine._requests[request_id]
        assert state.seq is None, "the request was admitted before the gate opened"
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        drained.clear()                # the worker is inside _submit; it cannot drain
        gate.release.set()
        await wait_event(gate.left, "left _submit")
        # Either _submit closed it (patched) or the next control pass aborts the
        # Sequence it just admitted (unpatched).  Both are done after one drain.
        await wait_event(drained, "drained the control queue")

        assert engine.stats()["requests"] == expected_requests, (
            f"the abandoned request was admitted anyway ({engine.stats()['requests']} admissions)"
        )
        assert request_id not in engine._requests
        assert request_id not in engine._seq_to_request.values()
    finally:
        engine._submit = gate._real


async def repeated_close(engine, calls):
    """Five connect/disconnect cycles must leave no bookkeeping behind."""
    for cycle in range(5):
        request_id = f"cycle-{cycle}"
        calls.clear()
        await close_after_admission(engine, calls, request_id)
        assert engine._requests == {}, f"cycle {cycle} leaked {engine._requests}"
        assert engine._seq_to_request == {}, f"cycle {cycle} leaked {engine._seq_to_request}"
    assert engine.stats()["active_requests"] == 0
    scheduler = engine.engine.scheduler.stats()
    assert scheduler["num_free_kvcache_blocks"] == scheduler["num_kvcache_blocks"]


async def drain_text(stream) -> str:
    """Concatenate every delta of one generate() stream."""
    text = ""
    async for chunk in stream:
        text = chunk.outputs[0].text
    return text


async def assert_duplicate_refused(engine, params, request_id):
    """The duplicate must raise ``ValueError`` on its first iteration.

    Bounded by ``wait_for`` so an admitted duplicate shows up as a clean
    ``pytest.fail`` instead of a 20 s hang (that hang *is* the bug: the second
    request waits for a stream nobody will ever feed).
    """
    stream = engine.generate(PROMPT, params, request_id)
    try:
        chunk = await asyncio.wait_for(stream.__anext__(), 5.0)
    except ValueError as exc:
        assert request_id in str(exc) and "already in flight" in str(exc), str(exc)
    except asyncio.TimeoutError:
        pytest.fail("the duplicate request_id was admitted instead of refused")
    else:  # pragma: no cover - only reachable before the fix
        pytest.fail(f"the duplicate request_id produced output: {chunk.outputs[0].text!r}")


async def park_worker(engine):
    """Freeze the worker inside step() and return the gate that unfreezes it."""
    gate = _Gate(engine.engine.step, lambda: True)
    engine.engine.step = gate
    return gate


def test_duplicate_live_request_id_is_refused_and_survivor_completes(tiny_model):
    """A duplicate id must be refused, not silently evict the request in flight.

    Before the fix ``generate`` overwrote ``_requests[request_id]``.  The
    incumbent's sequence stayed in the batch but its id resolved to the *new*
    state, so the next step hit ``assert detokenizer is not None`` in
    ``_process``: the worker thread died fatally, the incumbent's stream never
    received a terminal item (it hung forever) and its KV block leaked.
    """
    engine = make_engine(tiny_model)
    params = SamplingParams(max_tokens=64, ignore_eos=True, temperature=0.0)

    async def scenario():
        reference = await drain_text(engine.generate(PROMPT, params, "reference"))

        stream = engine.generate(PROMPT, params, "dup-a")
        await stream.__anext__()  # the incumbent is now decoding
        gate = await park_worker(engine)
        try:
            parked = asyncio.ensure_future(stream.__anext__())
            await wait_event(gate.entered, "entered step()")

            incumbent = engine._requests["dup-a"]
            seq = incumbent.seq
            assert seq is not None

            await assert_duplicate_refused(engine, params, "dup-a")

            assert engine.is_fatal() is False, "refusing a duplicate must not kill the worker"
            assert engine._requests["dup-a"] is incumbent, "the incumbent lost its slot"
            assert engine._seq_to_request[seq.seq_id] == "dup-a"
            assert engine.stats()["active_requests"] == 1

            gate.release.set()
            await wait_event(gate.left, "left step()")
            await parked
            text = await drain_text(stream)
        finally:
            gate.release.set()
            engine.engine.step = gate._real

        assert text == reference, "the surviving request produced different text"
        assert seq.num_completion_tokens == 64
        assert engine.is_fatal() is False
        assert engine._requests == {}
        assert engine._seq_to_request == {}
        scheduler = engine.engine.scheduler.stats()
        assert scheduler["num_free_kvcache_blocks"] == scheduler["num_kvcache_blocks"], (
            "a refused duplicate must not leak or strand a KV block"
        )

    asyncio.run(asyncio.wait_for(scenario(), TIMEOUT))


def test_refused_duplicate_queues_nothing_and_keeps_the_incumbent_streaming(tiny_model):
    """The refusal happens before the enqueue, so no inert work is left behind."""
    engine = make_engine(tiny_model)
    params = SamplingParams(max_tokens=64, ignore_eos=True, temperature=0.0)

    async def scenario():
        stream = engine.generate(PROMPT, params, "dup-b")
        await stream.__anext__()
        gate = await park_worker(engine)
        try:
            parked = asyncio.ensure_future(stream.__anext__())
            await wait_event(gate.entered, "entered step()")

            queued_before = (engine._inbound.qsize(), engine._control.qsize(), engine._stats["waiting"])
            await assert_duplicate_refused(engine, params, "dup-b")

            assert engine._inbound.qsize() == queued_before[0], "the refused request was enqueued"
            assert engine._control.qsize() == queued_before[1], (
                "the refused request queued a control message that would abort the incumbent"
            )
            assert engine._stats["waiting"] == queued_before[2]

            gate.release.set()
            await wait_event(gate.left, "left step()")
            await parked
            chunks = []
            async for chunk in stream:
                chunks.append(chunk)
        finally:
            gate.release.set()
            engine.engine.step = gate._real

        assert chunks, "the incumbent stopped streaming after a duplicate was refused"
        assert chunks[-1].outputs[0].finish_reason == "length", (
            f"finish_reason={chunks[-1].outputs[0].finish_reason!r}: the refusal aborted the incumbent"
        )
        assert engine.is_fatal() is False

    asyncio.run(asyncio.wait_for(scenario(), TIMEOUT))


def test_request_id_is_reusable_after_the_request_completed(tiny_model):
    """The claim is a reservation, not a permanent used-id set."""
    engine = make_engine(tiny_model)
    params = SamplingParams(max_tokens=8, ignore_eos=True, temperature=0.0)

    async def scenario():
        first = await drain_text(engine.generate(PROMPT, params, "again"))
        assert "again" not in engine._requests

        second = await drain_text(engine.generate(PROMPT, params, "again"))

        assert second == first
        assert engine._requests == {}
        assert engine._control.empty()
        assert engine.is_fatal() is False

    asyncio.run(asyncio.wait_for(scenario(), TIMEOUT))


def test_client_close_aborts_the_decoding_sequence(tiny_model):
    engine = make_engine(tiny_model)
    calls = record_aborts(engine)
    try:
        asyncio.run(asyncio.wait_for(close_after_admission(engine, calls), TIMEOUT))
    finally:
        asyncio.run(engine.shutdown())


def test_client_close_before_admission_is_never_admitted(tiny_model):
    engine = make_engine(tiny_model)
    try:
        asyncio.run(asyncio.wait_for(close_before_admission(engine, "idle-window", 0), TIMEOUT))
    finally:
        asyncio.run(engine.shutdown())


def test_client_close_before_admission_on_a_busy_engine(tiny_model):
    engine = make_engine(tiny_model)

    async def scenario():
        blocker = engine.generate(PROMPT, SamplingParams(max_tokens=96, ignore_eos=True), "blocker")
        blocker_task = asyncio.ensure_future(blocker.__anext__())
        await asyncio.wait_for(blocker_task, TIMEOUT)      # the engine is now decoding
        try:
            assert "blocker" in engine._requests, "the blocker is gone; the scenario degenerated"
            await close_before_admission(engine, "busy-window", 1)
        finally:
            blocker_task.cancel()
            try:
                await blocker_task
            except (asyncio.CancelledError, StopAsyncIteration):
                pass
            await blocker.aclose()

    try:
        asyncio.run(asyncio.wait_for(scenario(), TIMEOUT))
    finally:
        asyncio.run(engine.shutdown())


def test_repeated_client_close_leaks_no_bookkeeping(tiny_model):
    engine = make_engine(tiny_model)
    calls = record_aborts(engine)
    try:
        asyncio.run(asyncio.wait_for(repeated_close(engine, calls), TIMEOUT))
    finally:
        asyncio.run(engine.shutdown())


async def close_inside_add_request(engine, request_id, expected_requests):
    """Client leaves while ``add_request`` runs: the Sequence may exist, but must
    never be stepped.

    The 164007 guard runs before ``add_request``; this window is one frame later,
    so the Sequence is created and then has to be dropped inside ``_submit``.
    """
    drained = arm_drain_probe(engine)
    gate = _Gate(engine.engine.add_request, lambda prompt, params: True)
    engine.engine.add_request = gate
    try:
        stream = engine.generate(PROMPT, SamplingParams(max_tokens=64, ignore_eos=True), request_id)
        task = asyncio.ensure_future(stream.__anext__())
        await wait_event(gate.entered, f"reached add_request for {request_id}")

        state = engine._requests[request_id]
        assert state.seq is None, "the request was admitted before the gate opened"
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        drained.clear()                # the worker is inside add_request
        gate.release.set()
        await wait_event(gate.left, "left add_request")
        await wait_event(drained, "drained the control queue")

        assert engine.stats()["requests"] == expected_requests, (
            f"the abandoned request was registered ({engine.stats()['requests']} admissions)"
        )
        assert request_id not in engine._requests
        assert request_id not in engine._seq_to_request.values()
        scheduler = engine.engine.scheduler.stats()
        assert scheduler["num_free_kvcache_blocks"] == scheduler["num_kvcache_blocks"], (
            "the Sequence created inside add_request kept its KV blocks"
        )
    finally:
        engine.engine.add_request = gate._real


def test_client_close_inside_add_request_admits_nothing(tiny_model):
    engine = make_engine(tiny_model)
    try:
        asyncio.run(asyncio.wait_for(close_inside_add_request(engine, "add-request-window", 0), TIMEOUT))
    finally:
        asyncio.run(engine.shutdown())


# --------------------------------------------------------------------- metrics
# Retirement is a stats boundary.  ``api_server.metrics`` projects ``stats()``
# verbatim, so a snapshot that is never republished after the last request
# retires keeps reporting a phantom running sequence and a non-zero KV ratio
# forever -- even though every block is free and nothing is decoding.

IDLE_PROMPT = "w3 w4 w5 w6 w7 w8 w9 w10 w11 w12"


async def _wait_until(predicate, what, timeout=10.0):
    step = 0.005
    waited = 0.0
    while waited < timeout:
        if predicate():
            return
        await asyncio.sleep(step)
        waited += step
    raise AssertionError(f"timed out waiting for {what}")


async def _drain(stream):
    """Consume a generate() stream to its end, discarding chunks."""
    async for _ in stream:
        pass


def test_metrics_return_to_idle_after_abort(tiny_model):
    async def scenario():
        engine = make_engine(tiny_model)
        try:
            stream = engine.generate(
                IDLE_PROMPT, SamplingParams(max_tokens=64, ignore_eos=True), "abort-me"
            )
            consumer = asyncio.ensure_future(_drain(stream))
            await _wait_until(lambda: engine.stats()["running"] == 1, "a busy snapshot")
            assert engine.stats()["kv_cache_usage"] > 0, "precondition: KV in use"

            consumer.cancel()
            with pytest.raises(asyncio.CancelledError):
                await consumer
            await engine.abort("abort-me")
            await _wait_until(lambda: engine.stats()["active_requests"] == 0, "the abort to retire it")

            # The abort is retired; the engine is idle and will never step again.
            await _wait_until(
                lambda: (engine.stats()["running"], engine.stats()["kv_cache_usage"]) == (0, 0.0),
                f"stats to return to idle, still {engine.stats()}",
            )
            assert engine.stats()["num_free_kvcache_blocks"] == engine.stats()["num_kvcache_blocks"]
        finally:
            await engine.shutdown()

    asyncio.run(scenario())


def test_metrics_return_to_idle_after_fatal_worker_exit(tiny_model):
    """Worst case: a busy snapshot was published, then the worker died."""

    async def scenario():
        engine = make_engine(tiny_model)
        try:
            stream = engine.generate(
                IDLE_PROMPT, SamplingParams(max_tokens=64, ignore_eos=True), "fatal-me"
            )
            consumer = asyncio.ensure_future(_drain(stream))
            await _wait_until(lambda: engine.stats()["running"] == 1, "a busy snapshot")
            assert engine.stats()["kv_cache_usage"] > 0, "precondition: busy snapshot published"

            crash_engine(engine, "kernel died during decode")
            with pytest.raises(RuntimeError):
                await consumer
            await wait_for_fatal(engine, "kernel died during decode")

            # A dead worker decodes nothing and holds nothing: report idle.
            await _wait_until(
                lambda: (engine.stats()["running"], engine.stats()["kv_cache_usage"]) == (0, 0.0),
                f"stats to return to idle, still {engine.stats()}",
            )
        finally:
            await engine.shutdown()

    asyncio.run(scenario())

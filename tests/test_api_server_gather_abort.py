"""A failing candidate must not leave its siblings decoding.

``asyncio.gather`` propagates the first exception but does not cancel the other
awaitables, so a bare ``gather`` over :func:`_collect` left the surviving
candidates running after the handler had already produced an error.  Those
generators then exhausted normally, which is the state in which
``AsyncLLMEngine.generate``'s ``finally`` skips its abort (it only queues one
``if not state.finished``), so the abandoned sequences were never aborted.

``test_the_old_bare_gather_shape_drains_siblings`` is the witness for that old
shape and keeps passing on purpose: it documents the behaviour the helper
exists to prevent.  The remaining tests pin :func:`_collect_all` -- cleanup
happens before the error leaves the helper, and the error is the same object.

No timing or cost is asserted anywhere here: the size of the wasted work is
unmeasured.
"""

import asyncio

import pytest

from mini_vllm.server.api_server import _collect_all

TOKENS = 20


def make_candidate(tag, log, boom=None, fail_at=None, tokens=TOKENS):
    """A fake ``engine.generate`` that records every token and its own teardown."""

    async def generate():
        try:
            for i in range(tokens):
                if boom is not None and i == fail_at:
                    raise boom
                log.append(f"{tag}:{i}")
                await asyncio.sleep(0.02)
                yield i
        except asyncio.CancelledError:
            log.append(f"{tag}:cancelled")
            raise
        finally:
            log.append(f"{tag}:closed")

    return generate()


class FakeEngine:
    """Hands out the pre-built candidate generators in call order."""

    def __init__(self, factories):
        self._factories = list(factories)
        self.calls = []

    def generate(self, prompt, params, request_id):
        self.calls.append(request_id)
        return self._factories.pop(0)()


def emitted(log, tag):
    return len([entry for entry in log if entry.startswith(f"{tag}:") and entry[-1].isdigit()])


async def _old_collect(agen):
    last = None
    async for output in agen:
        last = output
    return last


def test_the_old_bare_gather_shape_drains_siblings():
    """Witness: with a bare gather the siblings run on and are not cancelled."""
    log = []
    boom = RuntimeError("cand-a boom")
    gens = [
        make_candidate("a", log, boom=boom, fail_at=1),
        make_candidate("b", log),
        make_candidate("c", log),
    ]

    async def scenario():
        try:
            return await asyncio.gather(*[_old_collect(agen) for agen in gens])
        except BaseException:
            # The handler's caller would have returned an error here; the loop
            # keeps running, so give the survivors time to finish on their own
            # before asyncio.run cancels whatever is left at teardown.
            await asyncio.sleep(TOKENS * 0.02 + 0.2)
            raise

    with pytest.raises(RuntimeError) as raised:
        asyncio.run(scenario())

    assert raised.value is boom
    # Both survivors reached the last token, i.e. they decoded to the cap after
    # the caller already had the error, and neither was ever cancelled.
    assert emitted(log, "b") == TOKENS
    assert emitted(log, "c") == TOKENS
    assert "b:cancelled" not in log
    assert "c:cancelled" not in log


def test_collect_all_closes_the_survivors_before_the_error_leaves():
    log = []
    boom = RuntimeError("cand-a boom")
    engine = FakeEngine(
        [
            lambda: make_candidate("a", log, boom=boom, fail_at=1),
            lambda: make_candidate("b", log),
            lambda: make_candidate("c", log),
        ]
    )
    jobs = [("p", None, "rid-0"), ("p", None, "rid-1"), ("p", None, "rid-2")]

    with pytest.raises(RuntimeError) as raised:
        asyncio.run(_collect_all(engine, jobs))

    # Same exception object, not a copy or a wrapper.
    assert raised.value is boom
    # Same creation order as the job list.
    assert engine.calls == ["rid-0", "rid-1", "rid-2"]
    # By the time the error left the helper every generator is closed and the
    # survivors stopped well short of the cap.
    assert emitted(log, "a") == 1  # it yielded token 0, then raised on token 1
    assert emitted(log, "b") < TOKENS
    assert emitted(log, "c") < TOKENS
    assert log.count("b:closed") == 1
    assert log.count("c:closed") == 1
    assert log.count("a:closed") == 1
    # Teardown went through cancellation, not through exhausting the sequence.
    assert "b:cancelled" in log
    assert "c:cancelled" in log


def test_collect_all_returns_results_in_job_order_on_success():
    log = []
    engine = FakeEngine(
        [
            lambda: make_candidate("a", log),
            lambda: make_candidate("b", log),
            lambda: make_candidate("c", log),
        ]
    )
    jobs = [("p", None, "rid-0"), ("p", None, "rid-1"), ("p", None, "rid-2")]

    results = asyncio.run(_collect_all(engine, jobs))

    assert engine.calls == ["rid-0", "rid-1", "rid-2"]
    assert results == [TOKENS - 1, TOKENS - 1, TOKENS - 1]
    # Closing an already-exhausted generator is a no-op, once per generator.
    assert log.count("a:closed") == 1
    assert log.count("b:closed") == 1
    assert log.count("c:closed") == 1
    assert "b:cancelled" not in log

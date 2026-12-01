"""``stop``/``stop_token_ids`` must be bounded at construction time.

Both fields cost *per generated token*, and the schema let a client choose that
cost freely: ``Scheduler._finish_reason`` scans the id list linearly on every
step, ``ModelRunner.prepare_bans`` rebuilds a ``set`` from it per row per step,
and ``Detokenizer._first_stop`` runs one ``str.find`` per stop string per token
over the accumulated text.  A single small request body could therefore pin a
core for as long as the completion runs.

The cap lives in ``SamplingParams.__post_init__`` -- not in the pydantic schema
and not in the HTTP handler -- because the server is only one of the callers:
``BenchGate``, the CLI and library users all construct ``SamplingParams``
directly.  These tests therefore build the object directly as well, so a fix
that only tightens ``protocol.py`` keeps them red.
"""

import pytest

from mini_vllm.sampling_params import (
    _MAX_STOP_SEQUENCES,
    _MAX_STOP_TOKEN_IDS,
    SamplingParams,
)


def test_stop_cap_rejects_too_many_sequences():
    with pytest.raises(ValueError, match="stop must contain at most"):
        SamplingParams(stop=[f"w{i} " for i in range(_MAX_STOP_SEQUENCES + 1)])

    # A bare string is one sequence, no matter how long it is.
    assert SamplingParams(stop="x" * 10_000).stop == ["x" * 10_000]


def test_stop_cap_rejects_too_many_token_ids():
    with pytest.raises(ValueError, match="stop_token_ids must contain at most"):
        SamplingParams(stop_token_ids=list(range(_MAX_STOP_TOKEN_IDS + 1)))


def test_stop_cap_boundary_is_kept():
    """Both limits are inclusive: exactly-N must still be accepted verbatim.

    This is what kills an off-by-one cap (``>=``) and a cap that drops entries
    instead of refusing the request.
    """
    stops = [f"w{i} " for i in range(_MAX_STOP_SEQUENCES)]
    ids = list(range(_MAX_STOP_TOKEN_IDS))
    params = SamplingParams(stop=stops, stop_token_ids=ids)
    assert params.stop == stops
    assert params.stop_token_ids == ids


def test_stop_cap_counts_sequences_after_the_empty_filter():
    """Blank entries were already dropped before the cap, so they stay free.

    The cap runs *after* the existing ``if s`` filter on purpose: a request that
    stops on nothing must not pay a 400, and a client must not be able to trip
    the limit with whitespace-only strings that the detokenizer never sees.
    """
    params = SamplingParams(stop=[""] * 50 + ["ab"])
    assert params.stop == ["ab"]

    # ...but real sequences still count, filter or no filter.
    with pytest.raises(ValueError, match="stop must contain at most"):
        SamplingParams(stop=[""] * 10 + [f"w{i} " for i in range(_MAX_STOP_SEQUENCES + 1)])


def test_stop_cap_leaves_defaults_alone():
    """No stop at all must not trip either branch (``None`` and ``[]`` agree)."""
    for kwargs in ({}, {"stop": None}, {"stop": []}, {"stop_token_ids": []}):
        params = SamplingParams(**kwargs)
        assert params.stop == []
        assert params.stop_token_ids == []

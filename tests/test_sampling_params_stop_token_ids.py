"""``stop_token_ids`` must be validated, not coerced.

``SamplingParams.__post_init__`` used to normalise the field with a bare
``[int(t) for t in (self.stop_token_ids or [])]``.  ``int()`` is a conversion,
not a check, so it silently rewrites the caller's request: ``1.9`` becomes ``1``,
``True`` becomes ``1`` and ``"7"`` becomes ``7``.  The rewritten id is then what
``Scheduler._finish_reason`` compares with ``token_id in params.stop_token_ids``
and what the detokenizer withholds and trims (``utils/detokenizer.py``), so a
request stops on a token it never asked for with no diagnostic.  The remaining
failures are not even ``ValueError`` -- ``[None]`` and ``[{"a": 1}]`` raise
``TypeError``, ``[float("inf")]`` raises ``OverflowError`` and a bare scalar
raises ``TypeError: 'int' object is not iterable`` -- so the documented
``ValueError -> 400`` handler cannot name the field.

The validation doctrine already exists in the tree: ``Sequence.__init__`` uses
``numbers.Integral`` for prompt token ids and ``SamplingParams._require_int``
refuses ``bool`` for counts.  This file pins the same ladder for stop ids, next
to the sibling ``stop``-string guard that cycle 163002 landed one line above.
"""

import numpy as np
import pytest

from mini_vllm.sampling_params import SamplingParams


@pytest.mark.parametrize(
    "bad_entry, shown",
    [
        (1.9, "1.9 (float)"),
        ("7", "'7' (str)"),
        (True, "True (bool)"),
        (None, "None (NoneType)"),
        (float("inf"), "inf (float)"),
        ({"a": 1}, "{'a': 1} (dict)"),
    ],
)
def test_a_non_integral_stop_id_is_refused_rather_than_rewritten(bad_entry, shown):
    with pytest.raises(ValueError, match="stop_token_ids entries must be integers"):
        SamplingParams(temperature=0.0, max_tokens=8, stop_token_ids=[bad_entry])


def test_a_bare_scalar_is_refused_by_name_not_by_TypeError():
    with pytest.raises(ValueError, match="stop_token_ids must be a list"):
        SamplingParams(temperature=0.0, max_tokens=8, stop_token_ids=5)


def test_the_refusal_names_the_offending_value():
    # ``True`` is refused for being a bool, not for its numeric value: an id of
    # 1 has to be written 1, and the message says which value it saw.
    with pytest.raises(ValueError, match="got True \\(bool\\)"):
        SamplingParams(temperature=0.0, max_tokens=8, stop_token_ids=[True])


def test_real_ids_and_numpy_ints_are_still_accepted():
    params = SamplingParams(
        temperature=0.0, max_tokens=8, stop_token_ids=[0, 50256, np.int64(7)]
    )
    assert params.stop_token_ids == [0, 50256, 7]
    assert all(type(t) is int for t in params.stop_token_ids)


def test_a_tuple_and_a_missing_field_still_normalise():
    assert SamplingParams(
        temperature=0.0, max_tokens=8, stop_token_ids=(3, 4)
    ).stop_token_ids == [3, 4]
    assert SamplingParams(temperature=0.0, max_tokens=8, stop_token_ids=None).stop_token_ids == []
    assert SamplingParams(temperature=0.0, max_tokens=8, stop_token_ids=[]).stop_token_ids == []


def test_the_bounded_id_list_still_pays_its_existing_error():
    # The _MAX_STOP_TOKEN_IDS bound is checked after normalisation and must keep
    # reporting itself (not the new per-entry guard) for a long legal list.
    with pytest.raises(ValueError, match="stop_token_ids must contain at most"):
        SamplingParams(
            temperature=0.0, max_tokens=8, stop_token_ids=list(range(129))
        )

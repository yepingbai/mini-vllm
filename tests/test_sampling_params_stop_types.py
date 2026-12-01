"""`SamplingParams` must reject bad `stop` / `stop_token_ids` elements at the door.

Before this test existed, ``mini_vllm/sampling_params.py`` filtered ``stop`` by
truthiness only and coerced ``stop_token_ids`` with ``int()``, so:

* ``stop=[123]``, ``["ok", 7]``, ``[b"ab"]``, ``[True]``, ``[3.5]`` all
  constructed successfully and then raised a bare ``TypeError`` from the decode
  path -- either ``max(len(s) ...)`` in ``IncrementalDetokenizer.__init__``
  (``utils/detokenizer.py:60``) or ``text.find(s)`` in ``_first_stop``
  (``utils/detokenizer.py:122``);
* ``stop_token_ids=[None]`` raised a bare ``TypeError`` from ``int()``,
  ``["abc"]`` raised an unrelated ``int()`` ``ValueError``, and ``[1.9]`` /
  ``[True]`` were silently truncated to the wrong token id.

The fix type-checks both sequences next to the existing count caps, so every
door (API server, async engine, sync engine) funnels through one ``ValueError``
instead of leaking a ``TypeError`` from arbitrary points downstream.
"""
import pytest

from mini_vllm.sampling_params import SamplingParams
from mini_vllm.utils.detokenizer import IncrementalDetokenizer


# ---- the defect: every one of these used to construct fine and blow up later

@pytest.mark.parametrize(
    "bad",
    # NOTE: a bare non-iterable scalar (``stop=123``) is a different code path --
    # it fails while the truthiness filter iterates it -- and is out of scope
    # here; every element-level case below is what reached the detokenizer.
    [[b"ab"], [True], [3.5], ["ok", 7], ["", 9]],
    ids=["bytes", "bool", "float", "mixed", "blank-then-int"],
)
def test_non_str_stop_element_is_rejected_at_construction(bad):
    with pytest.raises(ValueError, match="stop must contain only strings"):
        SamplingParams(stop=bad)


@pytest.mark.parametrize("bad", [[None], ["abc"], [True], [1.9]])
def test_non_int_stop_token_id_is_rejected_at_construction(bad):
    with pytest.raises(ValueError, match="stop_token_ids must contain only integers"):
        SamplingParams(stop_token_ids=bad)


# ---- value preservation: valid inputs keep their exact old behaviour

def test_valid_stop_list_unchanged():
    p = SamplingParams(stop=["</s>", "\n\n"])
    assert p.stop == ["</s>", "\n\n"]
    assert p.max_stop_len == 4
    # and the detokenizer the engine builds from it must not raise
    d = IncrementalDetokenizer(None, stop=p.stop, stop_token_ids=p.stop_token_ids)
    assert d._first_stop("abc</s>") == 3


def test_falsy_entries_still_dropped_silently():
    # value-preserving: None/"" never reached the detokenizer before either
    assert SamplingParams(stop=["", None]).stop == []
    assert SamplingParams(stop="abc").stop == ["abc"]


def test_valid_stop_token_ids_unchanged_and_in_range_semantics():
    assert SamplingParams(stop_token_ids=[0, 5, 50256]).stop_token_ids == [0, 5, 50256]
    assert SamplingParams(stop_token_ids=None).stop_token_ids == []
    # count caps from 0a4e1a7 still fire, with their own message
    with pytest.raises(ValueError, match="at most 128 ids"):
        SamplingParams(stop_token_ids=list(range(129)))
    with pytest.raises(ValueError, match="at most 4 sequences"):
        SamplingParams(stop=["a", "b", "c", "d", "e"])

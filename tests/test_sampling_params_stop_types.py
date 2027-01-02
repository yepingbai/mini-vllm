"""``stop`` must be a string or a list of *strings* at admission.

The schema is server-facing (``/v1/completions`` and ``/v1/chat/completions`` both
take ``stop`` straight off the wire), but ``SamplingParams.__post_init__`` only
filtered it by truthiness::

    if isinstance(self.stop, str):
        self.stop = [self.stop]
    self.stop = [s for s in (self.stop or []) if s]      # keeps any truthy object

The first code to touch such an entry is ``len(s)`` inside
``IncrementalDetokenizer.__init__`` (``mini_vllm/utils/detokenizer.py``,
``self._holdback = max(max((len(s) for s in self.stop), default=0) - 1, 0)``).
That constructor is called from ``AsyncEngine._submit`` *after* the
``try: seq = self.engine.add_request(...)`` block and *outside* it, so the
``TypeError`` unwinds through ``_drain_requests`` into ``_engine_loop``, where the
``except BaseException`` latches ``self._fatal``: one malformed ``stop`` entry
takes down the worker thread for every request, not just the offending one.

These tests pin the two halves of that story: the admission check refuses the
entry with a named ``ValueError``, and the detokenizer -- which is never reached
with a non-string once admission holds -- is shown to be the thing that would
otherwise raise.
"""

import pytest

from mini_vllm.sampling_params import SamplingParams
from mini_vllm.utils.detokenizer import IncrementalDetokenizer


def test_a_non_string_stop_entry_is_refused_at_admission():
    with pytest.raises(ValueError, match="stop entries must be strings, got int"):
        SamplingParams(temperature=0.0, max_tokens=8, stop=[5])


@pytest.mark.parametrize(
    "bad_entry, type_name",
    [
        ({"text": "\n\n"}, "dict"),
        (b"\n\n", "bytes"),
        (["\n\n"], "list"),
        (3.5, "float"),
    ],
)
def test_the_refusal_names_the_offending_type(bad_entry, type_name):
    with pytest.raises(ValueError, match=f"got {type_name}"):
        SamplingParams(temperature=0.0, max_tokens=8, stop=[bad_entry])


def test_a_bare_scalar_is_refused_by_name_not_by_TypeError():
    # Base behaviour: the comprehension below the old filter iterates ``5`` and
    # raises "TypeError: 'int' object is not iterable", which says nothing about
    # which field the caller got wrong.
    with pytest.raises(ValueError, match="stop must be a string or a list"):
        SamplingParams(temperature=0.0, max_tokens=8, stop=5)


def test_a_string_stop_is_still_wrapped_and_a_missing_stop_is_still_empty():
    assert SamplingParams(temperature=0.0, max_tokens=8, stop="\n\n").stop == ["\n\n"]
    assert SamplingParams(temperature=0.0, max_tokens=8, stop=None).stop == []


def test_empty_entries_are_still_dropped_rather_than_refused():
    # The truthiness filter predates the type check and must keep working: an
    # empty string matches at position 0 and would end every request instantly.
    params = SamplingParams(temperature=0.0, max_tokens=8, stop=["", " ", ""])
    assert params.stop == [" "]
    assert params.max_stop_len == 1


def test_admitted_params_always_build_a_detokenizer():
    # The end-to-end invariant: every object that survives admission is a string,
    # so the constructor that used to raise cannot be reached with a bad entry.
    # ``IncrementalDetokenizer.__init__`` only stores its tokenizer.
    params = SamplingParams(temperature=0.0, max_tokens=8, stop=["a", "", "b"])
    detokenizer = IncrementalDetokenizer(object(), stop=params.stop)
    assert detokenizer.stop == ["a", "b"]


def test_the_detokenizer_is_what_would_otherwise_raise():
    # Why admission has to refuse: this is the exact call ``AsyncEngine._submit``
    # makes outside its try block, so letting a non-string through is not a 400.
    with pytest.raises(TypeError):
        IncrementalDetokenizer(object(), stop=[5])

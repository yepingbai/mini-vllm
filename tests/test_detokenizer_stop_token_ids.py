"""A stop *token id* must not contribute its own text to the completion.

``stop=["###"]`` trims the marker, so ``stop_token_ids=[14374]`` (the same stop
spelled as an id, which is what the OpenAI API calls ``stop_token_ids``) must
trim it too.  Before this guard the id stayed in ``completion_token_ids`` and
was decoded as ordinary text, so the client saw ``"The answer is###"``.
"""

from mini_vllm.utils.detokenizer import IncrementalDetokenizer


class _PieceTokenizer:
    """Prefix-stable byte-ish tokenizer: token ``i`` decodes to ``PIECES[i]``."""

    PIECES = {0: "The", 1: " answer", 2: " is", 3: "###", 4: "\n\n"}

    def decode(self, token_ids, skip_special_tokens=False):
        return "".join(self.PIECES[i] for i in token_ids)


def _finish(ids, **kwargs):
    """Run the engine's own loop: ``update`` per step, then ``finalize``.

    The non-streaming engines report ``detokenizer.emitted`` after
    ``finalize``, so that is what a client receives.
    """
    detokenizer = IncrementalDetokenizer(_PieceTokenizer(), **kwargs)
    for n in range(1, len(ids) + 1):
        detokenizer.update(ids[:n])
    detokenizer.finalize(ids)
    return detokenizer.emitted


def test_stop_token_id_is_not_decoded_into_the_completion():
    ids = [0, 1, 2, 3]
    assert _finish(ids, stop_token_ids=[3]) == "The answer is"
    assert _finish(ids, stop=["###"]) == "The answer is"


def test_the_two_spellings_of_one_stop_agree():
    ids = [0, 1, 2, 3]
    assert _finish(ids, stop=["###"]) == _finish(ids, stop_token_ids=[3])


def test_a_multi_newline_stop_id_is_trimmed_too():
    ids = [0, 1, 4]
    assert _finish(ids, stop_token_ids=[4]) == "The answer"
    assert _finish(ids, stop=["\n\n"]) == "The answer"


def test_a_request_that_ends_on_length_keeps_its_text():
    # The last id is not a configured stop id: nothing may be trimmed.
    ids = [0, 1, 2]
    assert _finish(ids, stop_token_ids=[3]) == "The answer is"


def test_min_tokens_does_not_resurrect_the_stop_text():
    ids = [0, 1, 2, 3]
    assert _finish(ids, stop_token_ids=[3], min_tokens=3) == "The answer is"


def test_an_unknown_stop_id_leaves_the_completion_untouched():
    ids = [0, 1, 2]
    assert _finish(ids, stop_token_ids=[99]) == "The answer is"


def test_streaming_never_emits_the_stop_id_text():
    """The async stream forwards ``update()`` deltas before it knows the reason.

    ``_finish`` above only checks the final text, so the leak lived in the delta
    of the very step the stop id was drawn: a client saw ``"...is"`` then
    ``"###"``, then a run that ended with ``"The answer is"``.
    """
    ids = [0, 1, 2, 3]
    detokenizer = IncrementalDetokenizer(_PieceTokenizer(), stop_token_ids=[3])
    streamed = "".join(detokenizer.update(ids[: n + 1]) for n in range(len(ids)))
    assert "###" not in streamed
    streamed += detokenizer.finalize(ids, "stop")
    assert streamed == "The answer is"


def test_the_stop_id_holdback_does_not_delay_other_tokens():
    """Every non-stop token is emitted on its own step, one delta per step."""
    ids = [0, 1, 2, 3]
    detokenizer = IncrementalDetokenizer(_PieceTokenizer(), stop_token_ids=[3])
    assert [detokenizer.update(ids[: n + 1]) for n in range(len(ids))] == ["The", " answer", " is", ""]


def test_a_length_finish_that_lands_on_a_stop_id_keeps_its_text():
    """``_finish_reason`` checks the length limit first: this is not a stop."""
    ids = [0, 1, 2, 3]
    detokenizer = IncrementalDetokenizer(_PieceTokenizer(), stop_token_ids=[3])
    streamed = "".join(detokenizer.update(ids[: n + 1]) for n in range(len(ids)))
    streamed += detokenizer.finalize(ids, "length")
    assert streamed == "The answer is###"
    assert detokenizer.emitted == "The answer is###"


def test_a_stop_id_before_the_min_tokens_floor_is_delayed_one_step_only():
    """Withheld token is self-healing: the next update commits it, never lost."""
    ids = [0, 3, 1, 2]
    detokenizer = IncrementalDetokenizer(_PieceTokenizer(), stop_token_ids=[3], min_tokens=3)
    deltas = [detokenizer.update(ids[: n + 1]) for n in range(len(ids))]
    assert deltas == ["The", "", "### answer", " is"]
    assert detokenizer.finalize(ids, "length") == ""
    assert detokenizer.emitted == "The### answer is"

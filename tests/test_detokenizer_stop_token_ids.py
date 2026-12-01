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

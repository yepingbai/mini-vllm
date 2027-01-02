"""``finalize`` must not let a stop token id leak when the buffer diverged.

``finalize`` decides whether to trim a trailing stop *token id* by asking
whether the incremental buffer ``_text`` starts with a fresh decode of
``token_ids[:-1]``.  Those are two different decodings: ``_text`` is grown from
context-window appends, and ``_decode_pending`` deliberately falls back to a
full re-decode when the window is not prefix-stable.  A tokenizer that rewrites
an earlier character (``decode(["a", " "])`` is ``"a "`` while
``decode(["a", " ", "."])`` is ``"a."``) therefore makes the prefix test fail
and the trim silently no-ops, so the stop token's own text is served while the
same stop written as a string is trimmed.
"""

from mini_vllm.utils.detokenizer import IncrementalDetokenizer


class _RewritingTokenizer:
    """Decodes tokens separately but then rewrites ``" ."`` into ``"."``."""

    PIECES = {1: "a", 2: " ", 3: ".", 4: "b"}

    def decode(self, token_ids, skip_special_tokens=False):
        return "".join(self.PIECES[i] for i in token_ids).replace(" .", ".")


class _PieceTokenizer:
    PIECES = {1: "a", 2: "b", 3: "###"}

    def decode(self, token_ids, skip_special_tokens=False):
        return "".join(self.PIECES[i] for i in token_ids)


def _finish(tokenizer, ids, **kwargs):
    """Drive the engine's own loop and return what a client would receive."""
    detokenizer = IncrementalDetokenizer(tokenizer, **kwargs)
    for n in range(1, len(ids) + 1):
        detokenizer.update(ids[:n])
    detokenizer.finalize(ids, reason="stop")
    return detokenizer.emitted


def test_a_rewriting_tokenizer_does_not_leak_the_stop_token_text():
    # The completion is what the tokenizer decodes for ``token_ids[:-1]``; the
    # stop id's own "." must not appear anywhere in it.
    assert _finish(_RewritingTokenizer(), [1, 2, 3], stop_token_ids=[3]) == "a"


def test_a_rewriting_tokenizer_trims_like_the_same_stop_as_a_string():
    by_id = _finish(_RewritingTokenizer(), [1, 2, 3], stop_token_ids=[3])
    by_string = _finish(_RewritingTokenizer(), [1, 2, 3], stop=["."])
    assert by_id == by_string == "a"


def test_a_prefix_stable_tokenizer_still_trims_its_stop_id():
    assert _finish(_PieceTokenizer(), [1, 2, 3], stop_token_ids=[3]) == "ab"


def test_a_length_finish_keeps_the_stop_id_text():
    detokenizer = IncrementalDetokenizer(_RewritingTokenizer(), stop_token_ids=[3])
    for n in range(1, 4):
        detokenizer.update([1, 2, 3][:n])
    detokenizer.finalize([1, 2, 3], reason="length")
    assert detokenizer.emitted == "a."

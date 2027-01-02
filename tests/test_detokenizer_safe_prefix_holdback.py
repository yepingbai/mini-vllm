"""The stop-string holdback has to be measured after the partial-char strip.

``IncrementalDetokenizer`` holds back the last ``max(len(stop)) - 1`` characters
so a stop string is never emitted before it can be recognised, and separately it
withholds a trailing ``U+FFFD`` (a multi-byte character split across tokens).
``_safe_prefix`` did both in one expression, but it computed the holdback from
``len(text)`` while the partial-char guard had already chosen a shorter ``end``:

    end = max(0, min(end, len(text) - self._holdback))

so when the text ended in ``U+FFFD`` the holdback was spent on the character that
is *not* being emitted and the stream released one real character too many --
exactly the first character of a stop string whose preceding characters are still
being held.

Reaching that state needs ``_text`` to end in ``U+FFFD`` at ``update`` time: the
incremental path refuses to commit such a text, but ``_commit``'s
non-prefix-stable fallback assigns ``self._text = self.decode(token_ids)``
without the guard.  The tokenizer below forces that fallback the way a real
``clean_up_tokenization_spaces`` tokenizer does, by rewriting an earlier
character when the next token arrives (``decode([" . "])`` is ``" . "`` while
``decode([" . ", "x"])`` is ``". x"``), and it renders an incomplete multi-byte
character as ``U+FFFD`` until the rest of it lands.

The fix takes the holdback off the stripped end (``end - holdback``), which is
identical to the old arithmetic whenever the text does not end in ``U+FFFD``.
"""

import pytest

from mini_vllm.utils.detokenizer import IncrementalDetokenizer

REPLACEMENT = "\ufffd"


class CleanupTokenizer:
    """Rewrites a leading ``" ."`` to ``"."`` once a second token arrives.

    That is the standard ``clean_up_tokenization_spaces`` behaviour and it makes
    the incremental context window non-prefix-stable, which is the only way
    ``_text`` can come to end in ``U+FFFD``.
    """

    PIECES = {1: " .", 2: "", 3: "\u6c49"}

    def decode(self, token_ids, skip_special_tokens=True):
        text = "".join(self.PIECES[token_id] for token_id in token_ids)
        if 2 in token_ids and 3 not in token_ids:
            # id 2 is the first half of the character: until id 3 lands the
            # sequence ends mid-character and the tokenizer emits U+FFFD.
            text += REPLACEMENT
        if len(token_ids) > 1 and text.startswith(" ."):
            text = "." + text[2:]
        return text


@pytest.mark.parametrize("stop", [".\u6c49", ".\u6c49\u5b57"])
def test_the_incomplete_character_does_not_release_the_holdback(stop):
    detokenizer = IncrementalDetokenizer(CleanupTokenizer(), stop=[stop])
    # A longer stop holds back more, so the leading space may or may not be out.
    assert detokenizer.update([1]) in ("", " ")
    # Before the fix this returned "." -- the first character of the stop
    # string -- because the holdback was charged to the U+FFFD instead.
    assert detokenizer.update([1, 2]) == ""


def test_the_completed_character_never_reaches_the_client():
    detokenizer = IncrementalDetokenizer(CleanupTokenizer(), stop=[".\u6c49"])
    streamed = detokenizer.update([1]) + detokenizer.update([1, 2]) + detokenizer.update([1, 2, 3])
    assert detokenizer.finished_by_stop
    assert detokenizer.finalize([1, 2, 3], reason="stop") == ""
    # The completion stopped before its first character: nothing but the space
    # that preceded the stop string may have been streamed.
    assert streamed == " ", repr(streamed)


def test_no_delta_carries_a_prefix_of_the_stop_string():
    # The sharpest form of the assertion: whatever is streamed, no suffix of it
    # may be the beginning of a stop string.
    detokenizer = IncrementalDetokenizer(CleanupTokenizer(), stop=[".\u6c49"])
    deltas = [detokenizer.update([1]), detokenizer.update([1, 2]), detokenizer.update([1, 2, 3])]
    deltas.append(detokenizer.finalize([1, 2, 3], reason="stop"))
    stop = ".\u6c49"
    for delta in deltas:
        for length in range(1, len(stop)):
            assert not delta.endswith(stop[:length]), (deltas, delta, stop[:length])


def test_the_stripped_end_is_the_baseline_for_the_holdback():
    # Direct arithmetic pin: one holdback character means one character less
    # than the stripped end, not one less than the raw length.
    detokenizer = IncrementalDetokenizer(CleanupTokenizer(), stop=[".\u6c49"])
    assert detokenizer._holdback == 1
    assert detokenizer._safe_prefix("." + REPLACEMENT) == ""
    assert detokenizer._safe_prefix("." + REPLACEMENT * 2) == ""
    # Text without a partial character keeps the old arithmetic exactly.
    assert detokenizer._safe_prefix("abc") == "ab"
    assert detokenizer._safe_prefix("") == ""


def test_a_partial_character_is_still_withheld_without_a_stop_string():
    # Without a stop string the holdback is 0, so the partial-char guard alone
    # decides; the fix must not change that path.
    detokenizer = IncrementalDetokenizer(CleanupTokenizer(), stop=None)
    assert detokenizer._holdback == 0
    assert detokenizer.update([1]) == " ."
    assert detokenizer.update([1, 2]) == "."
    assert detokenizer.update([1, 2, 3]) == "\u6c49"

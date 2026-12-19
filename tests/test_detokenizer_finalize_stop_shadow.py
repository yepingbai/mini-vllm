"""A stop already streamed must not shadow a legal later stop at ``finalize``.

``update`` searches for a stop only at or after its *floor*, so a match below the
floor is passed over instead of vetoing the whole search (pinned by
``test_skipped_early_match_does_not_shadow_a_later_match``).  ``finalize`` had
the same rule shape inverted: it took the GLOBAL leftmost match and then
rejected the entire cut when that match sat behind ``self.emitted``.

When a request ends inside the ``min_tokens`` window after one stop occurrence
has already been delivered, the leftmost match is behind ``emitted`` (illegal to
cut, correct to ignore) but a second, still-unstreamed stop can be a perfectly
legal cut at ``index >= len(self.emitted)``.  The all-or-nothing veto returned
the completion with the configured stop string inside it.

The variable is the search offset: start the final search at
``max(floor, len(self.emitted))`` and accept any match found there.
"""

from mini_vllm.utils.detokenizer import IncrementalDetokenizer

ABCZ = {0: "a", 1: "b", 2: "c", 3: "z"}
ABCDXYZ = {0: "a", 1: "b", 2: "c", 3: "d", 4: "x", 5: "y", 6: "z"}


class TableTokenizer:
    """Lookup tokenizer; ``decode`` is a plain concatenation of the pieces."""

    def __init__(self, pieces):
        self.pieces = pieces

    def decode(self, token_ids, skip_special_tokens=True):
        return "".join(self.pieces[i] for i in token_ids)


def test_streamed_stop_does_not_shadow_a_legal_later_stop():
    """stop=['ab', 'z']: 'ab' is already out, but 'z' is a legal cut."""
    detok = IncrementalDetokenizer(
        TableTokenizer(ABCZ), stop=["ab", "z"], min_tokens=5
    )

    first = detok.update([0, 1, 2, 3])
    assert first == "abc", "premise: holdback is len(longest stop)-1, so 'z' is held"

    final = detok.finalize([0, 1, 2, 3], "length")

    assert detok.emitted == "abc", (
        f"finalize returned {detok.emitted!r}: the legal stop 'z' at index 3 is "
        "shadowed by the already-streamed match 'ab' at index 0, so a configured "
        "stop string reaches the client"
    )
    assert first + final == detok.emitted, "the delta stream must equal the final text"
    assert final == "", "the cut removes only the held-back 'z'"


def test_long_streamed_stop_does_not_shadow_a_short_later_stop():
    """stop=['abcd', 'z']: holdback 3 lets 'abcd' out; 'z' at 6 is still the cut."""
    detok = IncrementalDetokenizer(
        TableTokenizer(ABCDXYZ), stop=["abcd", "z"], min_tokens=10
    )

    first = detok.update([0, 1, 2, 3, 4, 5, 6])
    assert first == "abcd", "premise: 'x y z' are held back (len('abcd')-1 == 3)"

    final = detok.finalize([0, 1, 2, 3, 4, 5, 6], "length")

    assert detok.emitted == "abcdxy", (
        f"finalize returned {detok.emitted!r}: 'z' at index 6 >= emitted length 4 "
        "is a legal cut but the match at index 0 vetoed the whole search"
    )
    assert first + final == detok.emitted, "the delta stream must equal the final text"
    assert "z" not in detok.emitted


def test_both_finish_by_stop_because_the_cut_landed_on_a_stop():
    """The cut does land on a stop string, so the label is 'stop', not 'length'."""
    detok = IncrementalDetokenizer(
        TableTokenizer(ABCZ), stop=["ab", "z"], min_tokens=5
    )
    detok.update([0, 1, 2, 3])
    detok.finalize([0, 1, 2, 3], "length")

    assert detok.finished_by_stop is True


def test_a_streamed_stop_with_no_legal_later_match_still_keeps_the_text():
    """Revert-check: only a *legal* later match moves the cut.

    Here ``ab`` is the only stop and it is already delivered, so starting the
    search at ``len(emitted)`` finds nothing: the text is kept whole, the delta
    stream stays a prefix, and the finish is NOT relabelled 'stop'.  This is the
    223042 shape, and it must survive this change unchanged.
    """
    detok = IncrementalDetokenizer(
        TableTokenizer(ABCZ), stop=["ab"], min_tokens=5
    )

    first = detok.update([0, 1, 2])
    assert first == "ab", "premise: holdback 1 leaves 'ab' delivered and 'c' held"

    final = detok.finalize([0, 1, 2], "length")

    assert detok.emitted == "abc", (
        f"finalize returned {detok.emitted!r}: with no match at/after "
        f"len(emitted)={len(first)} there is no legal cut, so the text is kept"
    )
    assert first + final == detok.emitted
    assert detok.finished_by_stop is False, "a length finish must not relabel to 'stop'"

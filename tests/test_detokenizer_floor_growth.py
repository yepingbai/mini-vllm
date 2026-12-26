"""The ``min_tokens`` floor must stay exact when its scan is memoised.

``IncrementalDetokenizer._floor`` protects the first ``min_tokens`` tokens by
comparing the isolated prefix decode against the accumulated text.  That
comparison used to restart at character 0 on every step -- O(min_tokens) per
token -- so it now resumes from the previous agreement length.  Resuming is only
sound because ``_text`` is *appended* to on the normal path, and replaced only by
``_commit``'s full re-decode, which resets the memo.

These tests pin the observable consequence rather than the mechanism: a
detokenizer using the memoised scan must emit exactly what one using a
from-scratch scan emits, for every stop set and window size.
"""

import random

import pytest

from mini_vllm.utils.detokenizer import _REPLACEMENT_CHAR, IncrementalDetokenizer

pytestmark = pytest.mark.usefixtures("tiny_model")


def from_scratch_floor(self, text, token_ids):
    """The pre-memoisation implementation, kept here as the oracle.

    Served one instance at a time via monkeypatch, never in production.
    """
    if self.min_tokens <= 0:
        return 0
    if len(token_ids) < self.min_tokens:
        return len(text)
    if self._floor_prefix is None:
        self._floor_prefix = self.decode(token_ids[: self.min_tokens]).rstrip(_REPLACEMENT_CHAR)
    limit = min(len(self._floor_prefix), len(text))
    floor = 0
    while floor < limit and self._floor_prefix[floor] == text[floor]:
        floor += 1
    return floor


def drive(tokenizer, ids, stop, min_tokens):
    """Return (emitted text, finished_by_stop) for one token stream."""
    detok = IncrementalDetokenizer(tokenizer, stop=stop, min_tokens=min_tokens)
    chunks = [detok.update(ids[: i + 1]) for i in range(len(ids))]
    chunks.append(detok.finalize(ids))
    return "".join(chunks), detok.finished_by_stop


@pytest.mark.parametrize("min_tokens", [0, 1, 3, 8, 64])
def test_memoised_scan_emits_exactly_what_a_from_scratch_scan_emits(
    tokenizer, monkeypatch, min_tokens
):
    """Differential over random streams: the memo must be invisible to callers."""
    words = [f"w{i}" for i in range(40)]
    rng = random.Random(193007)
    compared = 0
    for _ in range(60):
        text = " ".join(rng.choice(words) for _ in range(rng.randint(4, 30)))
        ids = tokenizer.encode(text, add_special_tokens=False)
        if not ids:
            continue
        stop = rng.choice([[], ["w3"], ["w7", "w11"], ["w39"]])
        memoised = drive(tokenizer, ids, stop, min_tokens)

        monkeypatch.setattr(IncrementalDetokenizer, "_floor", from_scratch_floor)
        try:
            reference = drive(tokenizer, ids, stop, min_tokens)
        finally:
            monkeypatch.undo()

        assert memoised == reference, f"memoised scan diverged for stop={stop} on {text!r}"
        compared += 1
    assert compared >= 50


def test_min_tokens_zero_never_decodes_the_prefix(tokenizer):
    """The free path must stay free: no prefix decode when there is no window."""
    ids = tokenizer.encode("a b c d e f g h", add_special_tokens=False)
    detok = IncrementalDetokenizer(tokenizer, stop=["zzz"], min_tokens=0)
    for i in range(len(ids)):
        detok.update(ids[: i + 1])
    detok.finalize(ids)
    assert detok._floor_prefix is None
    assert detok._floor_len is None


class TableTokenizer:
    """Self-contained decoder: one character per id, no vocabulary needed."""

    FRAGMENTS = {0: "a", 1: "b", 2: "\ufffd", 3: "c"}

    def decode(self, token_ids, skip_special_tokens=True):
        return "".join(self.FRAGMENTS[i] for i in token_ids)


def test_prefix_that_outlasts_the_text_then_grows_into_agreement():
    """The memo is first written while ``_floor_prefix`` is longer than ``_text``.

    ``limit`` is ``min(len(prefix), len(text))``, so early calls stop at the end of
    the *text*, not at a disagreement. Resuming must therefore re-examine the
    characters a later token adds instead of treating the early stop as final:
    caching the exhausted state would report floor 0 and let the stop inside the
    protected window fire.
    """
    detok = IncrementalDetokenizer(TableTokenizer(), stop=["a"], min_tokens=3)
    ids = [0, 1, 2, 3]
    out = []
    for i in range(len(ids)):
        out.append(detok.update(ids[: i + 1]))
        assert not detok.finished_by_stop, f"stop fired inside the window at step {i + 1}"
    out.append(detok.finalize(ids))
    assert not detok.finished_by_stop
    assert "".join(out) == "ab\ufffdc"

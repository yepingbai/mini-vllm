"""A stop string that *straddles* the ``min_tokens`` floor must fire.

``_floor``'s contract is end-based: a stop string may not **end** at or below the
protected window (``mini_vllm/utils/detokenizer.py``, ``_floor`` docstring).  The
matcher used to be start-based (``text.find(s, floor)``), so a stop that begins
inside the window and continues past it matched neither branch -- its start was
below the floor (so it was never found) and its end was past the floor (so it was
not the documented "wholly inside" pass-over either).  The request then ran to
``max_tokens``, served the client its own stop string, and reported
``finish_reason="length"``.

``WordTokenizer`` below reproduces the real Qwen3-0.6B geometry that exposed this
(``The quick brown fox`` -> ``"quick brown"`` straddles the two-token floor of 9)
without needing the real checkpoint; the last test drives the same shape through
``LLMEngine.generate``.
"""

import pytest

from mini_vllm import LLMEngine, SamplingParams
from mini_vllm.utils.detokenizer import IncrementalDetokenizer

pytestmark = pytest.mark.usefixtures("tiny_model")

SENTENCE = "The quick brown fox jumps over the lazy dog"
# ``quick brown`` spans characters 4..15.  Two tokens ("The", " quick") put the
# floor at 9, strictly inside that span: the straddle this module is about.
STRADDLE_STOP = "quick brown"
STRADDLE_FLOOR = 9


class WordTokenizer:
    """Word-level pieces, one token each: ``decode(ids[:2]) == "The quick"``."""

    PIECES = ["The", " quick", " brown", " fox", " jumps", " over", " the", " lazy", " dog"]

    def decode(self, token_ids, skip_special_tokens=True):
        return "".join(self.PIECES[i] for i in token_ids)


def drive(tokenizer, ids, stop, min_tokens):
    detok = IncrementalDetokenizer(tokenizer, stop=[stop], min_tokens=min_tokens)
    deltas = [detok.update(ids[: i + 1]) for i in range(len(ids))]
    deltas.append(detok.finalize(ids, "length"))
    return detok, deltas


def test_a_straddling_stop_fires_and_cuts_at_its_start():
    tokenizer = WordTokenizer()
    ids = list(range(len(WordTokenizer.PIECES)))
    assert len(tokenizer.decode(ids[:2])) == STRADDLE_FLOOR

    detok, _ = drive(tokenizer, ids, STRADDLE_STOP, 2)

    assert detok.finished_by_stop, "the straddling stop string was missed"
    assert detok.emitted == "The ", detok.emitted


def test_the_floor_is_end_based_not_start_based():
    """Directly on the predicate: one match, five floors, one boundary."""
    detok = IncrementalDetokenizer(WordTokenizer(), stop=[STRADDLE_STOP], min_tokens=2)

    assert detok._first_stop(SENTENCE, 0) == 4  # no window: any match is legal
    assert detok._first_stop(SENTENCE, 4) == 4  # ends at 15 > 4
    assert detok._first_stop(SENTENCE, STRADDLE_FLOOR) == 4  # straddles: 15 > 9
    assert detok._first_stop(SENTENCE, 15) == -1  # ends *at* the floor: protected
    assert detok._first_stop(SENTENCE, 16) == -1


@pytest.mark.parametrize("min_tokens", [0, 1])
def test_below_the_straddle_the_stop_still_fires(min_tokens):
    """No regression on the wide-open paths the gate and default clients use."""
    tokenizer = WordTokenizer()
    ids = list(range(len(WordTokenizer.PIECES)))

    detok, deltas = drive(tokenizer, ids, STRADDLE_STOP, min_tokens)

    assert detok.finished_by_stop
    assert detok.emitted == "The "
    assert "".join(deltas) == "The "


def test_a_stop_wholly_inside_the_window_is_still_passed_over():
    """``min_tokens=3`` puts the floor at 15: the same stop ends *at* it."""
    tokenizer = WordTokenizer()
    ids = list(range(len(WordTokenizer.PIECES)))
    assert len(tokenizer.decode(ids[:3])) == 15

    detok, _ = drive(tokenizer, ids, STRADDLE_STOP, 3)

    assert not detok.finished_by_stop
    assert STRADDLE_STOP in detok.emitted


def test_the_cut_is_never_behind_what_was_already_streamed():
    """No retraction: every update is a forward extension of what was emitted."""
    tokenizer = WordTokenizer()
    ids = list(range(len(WordTokenizer.PIECES)))
    detok = IncrementalDetokenizer(tokenizer, stop=[STRADDLE_STOP], min_tokens=2)

    emitted = ""
    for i in range(len(ids)):
        emitted += detok.update(ids[: i + 1])
        assert detok.emitted.startswith(emitted), f"retracted at step {i + 1}"
        assert detok.emitted == emitted, f"buffered text leaked at step {i + 1}"
        if detok.finished_by_stop:
            break

    assert detok.finished_by_stop
    assert emitted == "The "


def test_finalize_also_honours_the_straddle():
    """The second call site: ``update`` never searched past the window here."""
    tokenizer = WordTokenizer()
    ids = list(range(len(WordTokenizer.PIECES)))
    detok = IncrementalDetokenizer(tokenizer, stop=[STRADDLE_STOP], min_tokens=2)

    streamed = ""
    for i in range(2):  # nothing is flushed yet: the whole span is held back
        streamed += detok.update(ids[: i + 1])
    assert streamed == ""
    assert not detok.finished_by_stop

    tail = detok.finalize(ids, "length")  # the straddle is only visible here

    assert detok.finished_by_stop
    assert streamed + tail == "The "
    assert detok.emitted == "The "


class TableTokenizer:
    """Two characters per token, so a test can choose the token boundaries."""

    PIECES = {0: "ab", 1: "cd", 2: "ef", 3: "gh"}

    def decode(self, token_ids, skip_special_tokens=True):
        return "".join(self.PIECES[i] for i in token_ids)


def test_every_straddle_offset_fires_and_every_wholly_inside_offset_does_not():
    """Sweep the floor across a stop's span: exactly the straddles change."""
    text = "abcdefgh"
    stop = "cdef"  # characters 2..6
    detok = IncrementalDetokenizer(TableTokenizer(), stop=[stop], min_tokens=1)

    for floor in range(0, len(text) + 2):
        expected = 2 if 2 + len(stop) > floor else -1
        assert detok._first_stop(text, floor) == expected, floor


def test_engine_stops_on_a_straddling_stop_instead_of_burning_the_budget(tiny_model):
    """End to end: the old code answered ``length`` with the stop text served."""
    kwargs = dict(
        device="cpu",
        dtype="float32",
        max_model_len=128,
        max_num_seqs=2,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )
    engine = LLMEngine(tiny_model, **kwargs)
    prompt = "w3 w4 w5 w6 w7"
    greedy = engine.generate(
        [prompt],
        SamplingParams(temperature=0.0, max_tokens=8, ignore_eos=True),
        use_tqdm=False,
    )[0]
    text = greedy["text"]
    floor = len(engine.tokenizer.decode(greedy["token_ids"][:2]))
    assert floor >= 4, f"tiny model floor too short to straddle: {floor}"
    start = floor - 2
    stop = text[start : floor + 2]
    assert len(stop) >= 4, (stop, text)
    assert stop in text[start:], (stop, text)

    result = engine.generate(
        [prompt],
        SamplingParams(
            temperature=0.0, max_tokens=8, ignore_eos=True, stop=[stop], min_tokens=2
        ),
        use_tqdm=False,
    )[0]

    assert result["finish_reason"] == "stop", (
        f"min_tokens=2 + a straddling stop did not stop "
        f"(finish_reason={result['finish_reason']!r}, {len(result['token_ids'])} tokens)"
    )
    assert stop not in result["text"], f"the stop string leaked: {result['text']!r}"
    assert len(result["token_ids"]) < len(greedy["token_ids"])

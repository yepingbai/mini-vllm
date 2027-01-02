"""``finalize`` may cut text it has not handed out yet, never text already streamed.

``update`` holds back at most ``len(stop) - 1`` characters, so the *first*
character of a stop string is always delivered.  When the request ends before
``min_tokens`` (a ``length`` finish with a long prompt, or an ``abort``),
``finalize`` used to reset its floor to 0 and cut the text back to the stop's
start -- which can be *behind* what ``update`` already returned.  The client
then owns a delta stream longer than the final text, and ``finished_by_stop``
mislabels the finish as ``"stop"``.

The cut is only legal while it removes text the caller has not seen yet, which
is exactly ``index >= len(self.emitted)``.
"""

import pytest

from mini_vllm import LLMEngine, SamplingParams
from mini_vllm.utils.detokenizer import IncrementalDetokenizer

PIECES = {0: "w3", 1: " w4", 2: " w5", 3: " w6"}


class StopTokenizer:
    """Table lookup whose text contains a one-character stop."""

    PIECES = {0: "w3", 1: "S"}

    def decode(self, token_ids, skip_special_tokens=True):
        return "".join(self.PIECES[i] for i in token_ids)


class StableTokenizer:
    """Prefix-stable table lookup: ``decode([0, 1])`` is ``"w3 w4"``."""

    def decode(self, token_ids, skip_special_tokens=True):
        return "".join(PIECES[i] for i in token_ids)


def streamed(detok, token_ids):
    """Run ``update`` once over ``token_ids`` and return what the caller saw."""
    return detok.update(list(token_ids))


def test_finalize_never_retracts_a_delta_update_already_streamed():
    """The exact shape a long prompt produces: length finish inside the window."""
    detok = IncrementalDetokenizer(StableTokenizer(), stop=["w4"], min_tokens=5)

    first = streamed(detok, [0, 1])
    assert first == "w3 w", "premise: the holdback is len(stop)-1, so 'w' is delivered"

    final = detok.finalize([0, 1], "length")

    assert first + final == detok.emitted, (
        f"the client streamed {first!r} then {final!r} but the final text is "
        f"{detok.emitted!r}: finalize retracted text that was already delivered"
    )
    assert detok.emitted.startswith(first)


@pytest.mark.parametrize("reason", ["length", "abort", "max_model_len"])
def test_no_finish_reason_may_hand_back_less_text_than_it_streamed(reason):
    detok = IncrementalDetokenizer(StableTokenizer(), stop=["w4"], min_tokens=5)
    first = streamed(detok, [0, 1])

    detok.finalize([0, 1], reason)

    assert detok.emitted.startswith(first), (
        f"finish_reason={reason!r} truncated the text to {detok.emitted!r} "
        f"after {first!r} had already been streamed"
    )
    assert len(detok.emitted) >= len(first)


def test_a_skipped_cut_does_not_claim_a_stop_finish():
    """``length``/``abort`` must not be relabelled ``"stop"`` by the retraction."""
    detok = IncrementalDetokenizer(StableTokenizer(), stop=["w4"], min_tokens=5)
    streamed(detok, [0, 1])

    detok.finalize([0, 1], "length")

    assert detok.finished_by_stop is False


def test_a_stop_string_first_seen_at_finalize_is_still_cut():
    """A stop that is not streamed yet must still be removed from the left-over text."""
    detok = IncrementalDetokenizer(StableTokenizer(), stop=["w5"], min_tokens=0)
    assert streamed(detok, [0, 1]) == "w3 w"

    detok.finalize([0, 1, 2])

    assert detok.emitted == "w3 w4 ", detok.emitted
    assert detok.finished_by_stop is True


def test_a_cut_that_lands_exactly_on_the_streamed_end_still_applies():
    """Boundary: the stop's first character is the first one *not* yet delivered."""
    detok = IncrementalDetokenizer(StopTokenizer(), stop=["S"], min_tokens=5)
    assert streamed(detok, [0]) == "w3", "a one-character stop holds nothing back"

    detok.finalize([0, 1], "length")

    assert detok.emitted == "w3", f"a stop at the streamed end leaked: {detok.emitted!r}"
    assert detok.finished_by_stop is True


def test_engine_reports_a_length_finish_that_streamed_past_a_stop_string(tiny_model):
    """End to end: the finish reason and the text must describe the same run.

    A 100-token prompt against ``max_model_len=128`` leaves 28 tokens, well below
    ``min_tokens=70``, so the request ends on ``length`` -- and a stop string the
    model emitted inside those 28 tokens must not shrink the returned text
    below the prefix the streaming path already handed out.
    """
    engine = LLMEngine(
        tiny_model,
        device="cpu",
        dtype="float32",
        max_model_len=128,
        max_num_seqs=2,
        max_num_batched_tokens=128,
        kvcache_block_size=4,
        num_kvcache_blocks=64,
        enforce_eager=True,
    )
    prompt = " ".join(f"w{i}" for i in range(3, 103))  # one WordLevel token per word
    reference = engine.generate(
        [prompt],
        SamplingParams(temperature=0.0, max_tokens=128, ignore_eos=True),
        use_tqdm=False,
    )[0]

    assert reference["finish_reason"] == "length"
    text = reference["text"]
    assert len(text) >= 6, f"need a stop substring to cut at, got {text!r}"
    stop = text[2:6]

    result = engine.generate(
        [prompt],
        SamplingParams(
            temperature=0.0,
            max_tokens=128,
            ignore_eos=True,
            stop=[stop],
            min_tokens=70,
        ),
        use_tqdm=False,
    )[0]

    assert result["token_ids"] == reference["token_ids"], (
        "the stop string must not change which tokens were generated"
    )
    assert result["finish_reason"] == "length", (
        f"a {len(result['token_ids'])}-token run that hit the length limit is "
        f"reported as {result['finish_reason']!r}"
    )
    assert result["text"] == text, (
        f"the returned text {result['text']!r} is shorter than the {text!r} the "
        "same tokens produced without a stop string"
    )

"""``min_tokens`` must also gate *string* stops, not only token-id stops.

Token-id terminals are protected twice -- ``Scheduler._finish_reason`` refuses to
end a request inside the window, and ``ModelRunner.prepare_bans`` keeps the id out
of the draw -- but a stop string was matched on the detokenized text with no such
guard, so ``min_tokens=20`` with ``stop=["\\n\\n"]`` ended after two tokens as soon
as the model emitted the string.  These tests pin the guard at the detokenizer,
where the string is matched.
"""

import pytest

from mini_vllm import LLMEngine, SamplingParams
from mini_vllm.utils.detokenizer import IncrementalDetokenizer

pytestmark = pytest.mark.usefixtures("tiny_model")


def tokens_for(tokenizer, text):
    return tokenizer.encode(text, add_special_tokens=False)


class CountingTokenizer:
    """Count decode calls so the ``min_tokens == 0`` path can prove it is free."""

    def __init__(self, inner):
        self.inner = inner
        self.calls = 0
        self.decoded_ids = 0

    def decode(self, token_ids, skip_special_tokens=True):
        self.calls += 1
        self.decoded_ids += len(token_ids)
        return self.inner.decode(token_ids, skip_special_tokens=skip_special_tokens)


class FragmentTokenizer:
    """Decode by table lookup; ``decode([0, 1])`` yields a held-back U+FFFD."""

    FRAGMENTS = {0: "a", 1: "b", 2: "\ufffd"}

    def decode(self, token_ids, skip_special_tokens=True):
        return "".join(self.FRAGMENTS[i] for i in token_ids)


def test_stop_string_inside_min_tokens_window_is_delayed_not_dropped(tokenizer):
    """The window delays a stop string; it must not turn into a permanent veto.

    ``w4`` starts inside the ``min_tokens=3`` window, so the request may not end
    at token 2.  At token 3 the window is satisfied and the stop is still there:
    ending there (and dropping the stop string) is what ``README.md`` promises
    ("stop ... 不会出现在输出里"); running on and echoing ``w4`` back as completion
    text is the leak this pins.
    """
    ids = tokens_for(tokenizer, "w3 w4 w5 w6 w7")
    detok = IncrementalDetokenizer(tokenizer, stop=["w4"], min_tokens=3)

    detok.update(ids[:2])
    assert not detok.finished_by_stop, "stop string fired inside the window"

    detok.update(ids[:3])
    assert detok.finished_by_stop, "stop string was suppressed past the window"
    assert "w4" not in detok.emitted
    assert detok.emitted == "w3 "

    assert detok.finalize(ids) == ""
    assert "w4" not in detok.emitted


def test_earliest_in_window_match_wins_once_the_window_is_met(tokenizer):
    """"w3" occurs at offset 0 and again after two tokens.

    Once ``min_tokens=2`` is satisfied the client's earliest occurrence is the one
    that stops the request, so the completion is the text *before* it -- and no
    part of the stop sequence is returned.  A floor anchored at the end of the
    window could only ever see the later occurrence, which is how the first one
    leaked back as content.
    """
    ids = tokens_for(tokenizer, "w3 w4 w3")
    detok = IncrementalDetokenizer(tokenizer, stop=["w3"], min_tokens=2)

    detok.update(ids[:1])
    assert not detok.finished_by_stop
    detok.update(ids[:2])
    assert detok.finished_by_stop
    assert detok.emitted == ""


def test_floor_zero_is_byte_identical_and_costs_no_extra_decode(tokenizer):
    ids = tokens_for(tokenizer, "w3 w4 w5 w6")

    implicit = CountingTokenizer(tokenizer)
    explicit = CountingTokenizer(tokenizer)
    a = IncrementalDetokenizer(implicit, stop=["w6"])
    b = IncrementalDetokenizer(explicit, stop=["w6"], min_tokens=0)

    deltas_a = [a.update(ids[: i + 1]) for i in range(len(ids))]
    deltas_b = [b.update(ids[: i + 1]) for i in range(len(ids))]
    deltas_a.append(a.finalize(ids))
    deltas_b.append(b.finalize(ids))

    assert deltas_a == deltas_b
    assert (a.emitted, a.finished_by_stop) == (b.emitted, b.finished_by_stop)
    assert (implicit.calls, implicit.decoded_ids) == (explicit.calls, explicit.decoded_ids)


def test_floor_is_a_token_count_gate_not_a_character_prefix():
    """``_floor`` encodes the delay: everything is eligible once the window is met.

    No prefix decode is involved any more, so a held-back U+FFFD cannot move the
    offset: below the window nothing is eligible, at the window everything is.
    """
    detok = IncrementalDetokenizer(FragmentTokenizer(), stop=["c"], min_tokens=3)

    assert detok._floor("abc", [0, 1]) == 3
    assert detok._first_stop("abc", 3) == -1
    assert detok._floor("abc", [0, 1, 2]) == 0
    assert detok._first_stop("abc", 0) == 2


def test_finalize_below_min_tokens_keeps_the_legacy_truncation(tokenizer):
    """A length-limited request can never reach the window; do not leak stop text."""
    ids = tokens_for(tokenizer, "w3 w4")
    detok = IncrementalDetokenizer(tokenizer, stop=["w4"], min_tokens=5)

    detok.update(ids[:1])
    detok.finalize(ids)

    assert detok.finished_by_stop
    assert detok.emitted.rstrip() == "w3"


def test_engine_honours_min_tokens_against_a_string_stop(tiny_model):
    """End to end: the string the model actually emits may not cut the window short."""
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
    greedy = engine.generate(
        ["w3 w4"],
        SamplingParams(temperature=0.0, max_tokens=8, ignore_eos=True),
        use_tqdm=False,
    )[0]
    stop = greedy["text"][:4] or "w"

    result = engine.generate(
        ["w3 w4"],
        SamplingParams(temperature=0.0, max_tokens=8, ignore_eos=True, stop=[stop], min_tokens=6),
        use_tqdm=False,
    )[0]

    assert len(result["token_ids"]) >= 6, (
        f"a stop string ended the request after {len(result['token_ids'])} tokens "
        f"despite min_tokens=6 (finish_reason={result['finish_reason']!r})"
    )


class CleanupTokenizer:
    """Mimics HF ``clean_up_tokenization_spaces=True``: ``" ."`` decodes as ``"."``.

    ``decode(["hello", " world", " "])`` really does end with a space, but
    ``decode(["hello", " world", " ", "."])`` does not -- the tokenizer rewrites
    text it has already produced, so it is not prefix-stable across that step.
    """

    PIECES = {0: "hello", 1: " world", 2: " ", 3: ".", 4: " again"}

    def decode(self, token_ids, skip_special_tokens=True):
        return "".join(self.PIECES[i] for i in token_ids).replace(" .", ".")


def test_isolated_prefix_decode_must_not_hide_a_later_stop():
    """The floor is derived from an isolated decode, the search runs on the real text.

    The isolated ``decode(ids[:3])`` ends with a space that the real text does not
    have, so a floor of ``len(prefix)`` lands one character past the ``"."`` that
    token 3 produced -- a legal stop, suppressed for the rest of the request.
    """
    ids = [0, 1, 2, 3]
    detok = IncrementalDetokenizer(CleanupTokenizer(), stop=["."], min_tokens=3)

    for i in range(len(ids)):
        detok.update(ids[:i + 1])

    assert detok.finished_by_stop, "the stop string after the window was suppressed"
    assert detok.emitted == "hello world"


def test_isolated_prefix_decode_must_not_hide_a_later_stop_at_finalize():
    """Same defect on the ``finalize`` call site, which recomputes the floor too."""
    ids = [1, 2, 3]
    detok = IncrementalDetokenizer(CleanupTokenizer(), stop=["."], min_tokens=2)

    detok.update(ids[:1])
    detok.finalize(ids)

    assert detok.finished_by_stop
    assert detok.emitted == " world"


class StableTokenizer:
    """Prefix-stable: every decode of a prefix is a prefix of the next."""

    PIECES = {0: "w3", 1: " w4", 2: " w5", 3: " w6"}

    def decode(self, token_ids, skip_special_tokens=True):
        return "".join(self.PIECES[i] for i in token_ids)


def test_prefix_stable_tokenizer_honours_the_delayed_stop():
    """A prefix-stable tokenizer must not change *where* the stop is found."""
    detok = IncrementalDetokenizer(StableTokenizer(), stop=["w4"], min_tokens=3)

    detok.update([0, 1])
    # Inside the window nothing may stop, and the occurrence that already
    # started must not be streamed in part: emission stops just before it.
    assert not detok.finished_by_stop
    assert detok.emitted == "w3 "

    detok.update([0, 1, 2])
    assert detok.finished_by_stop
    assert detok.emitted == "w3 "


def test_streaming_never_emits_part_of_a_delayed_stop():
    """A delayed stop must not be partially streamed before the window is met.

    Holdback only covers ``len(stop) - 1`` characters, so a stop that starts
    deep inside the window would otherwise stream its first characters and the
    request would then finish with a shorter body: the client would concatenate
    a fragment of its own stop sequence even though the final text is clean.
    """
    detok = IncrementalDetokenizer(StableTokenizer(), stop=["w4"], min_tokens=3)
    chunks = [detok.update([0, 1, 2][: i + 1]) for i in range(3)]
    chunks.append(detok.finalize([0, 1, 2]))

    streamed = "".join(chunks)
    assert "w4" not in streamed
    assert streamed == "w3 "
    assert detok.emitted == "w3 "


@pytest.mark.parametrize("min_tokens", [1, 2, 3])
def test_returned_text_never_contains_the_stop_sequence(min_tokens):
    """README: ``stop`` 不会出现在输出里 -- including when ``min_tokens`` is set."""
    ids = [0, 1, 2, 3]
    detok = IncrementalDetokenizer(StableTokenizer(), stop=["w4"], min_tokens=min_tokens)
    for i in range(len(ids)):
        detok.update(ids[: i + 1])
    detok.finalize(ids)

    assert detok.finished_by_stop
    assert "w4" not in detok.emitted
    assert detok.emitted == "w3 "


@pytest.mark.parametrize("min_tokens", [0, 1, 2, 3])
def test_stop_completed_by_the_min_tokens_th_token_is_honoured(min_tokens):
    """The window is ``min_tokens`` tokens, not ``min_tokens + 1``.

    ``w5`` is completed by the third token, so a request with ``min_tokens=3`` has
    already produced every token it was asked for when the stop string appears.
    Anchoring the search at the end of the window pushed the floor one token too
    far and suppressed the match forever.
    """
    detok = IncrementalDetokenizer(StableTokenizer(), stop=["w5"], min_tokens=min_tokens)
    for i in range(3):
        detok.update([0, 1, 2][: i + 1])

    assert detok.finished_by_stop
    assert "w5" not in detok.emitted
    assert detok.emitted == "w3 w4 "


def test_engine_never_returns_the_stop_string_with_min_tokens(tiny_model):
    """End to end: the model emits the client's stop string, ``min_tokens`` is set.

    The stop starts at the very first completion character, i.e. deep inside the
    window, and the model would keep producing tokens for ``max_tokens``.  The
    documented contract is that the completion may not contain the stop string.
    """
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
    greedy = engine.generate(
        ["w3 w4"],
        SamplingParams(temperature=0.0, max_tokens=8, ignore_eos=True),
        use_tqdm=False,
    )[0]
    stop = greedy["text"][:3] or "w"

    result = engine.generate(
        ["w3 w4"],
        SamplingParams(temperature=0.0, max_tokens=8, ignore_eos=True, stop=[stop], min_tokens=4),
        use_tqdm=False,
    )[0]

    assert stop not in result["text"], (
        f"completion echoed the client's stop string {stop!r} despite "
        f"finish_reason={result['finish_reason']!r}: {result['text']!r}"
    )
    assert result["finish_reason"] == "stop"
    assert len(result["token_ids"]) >= 4

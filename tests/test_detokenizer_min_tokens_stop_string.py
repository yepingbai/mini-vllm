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


def test_stop_string_inside_min_tokens_window_is_ignored(tokenizer):
    ids = tokens_for(tokenizer, "w3 w4 w5 w6 w7")
    detok = IncrementalDetokenizer(tokenizer, stop=["w4"], min_tokens=3)

    for i in range(len(ids)):
        detok.update(ids[: i + 1])
        assert not detok.finished_by_stop, f"stop string fired after {i + 1} tokens"

    detok.finalize(ids)
    assert not detok.finished_by_stop
    assert "w4" in detok.emitted


def test_skipped_early_match_does_not_shadow_a_later_match(tokenizer):
    """A match below the floor must be *passed over*, not used to veto the search.

    "w3" occurs at offset 0 (protected) and again after the first two tokens, so a
    gate that looks for the earliest match and then rejects it would leave the
    request unstopped forever.
    """
    ids = tokens_for(tokenizer, "w3 w4 w3")
    detok = IncrementalDetokenizer(tokenizer, stop=["w3"], min_tokens=2)

    detok.update(ids[:1])
    assert not detok.finished_by_stop
    detok.update(ids[:2])
    assert not detok.finished_by_stop
    detok.update(ids)

    assert detok.finished_by_stop
    assert detok.emitted == "w3 w4 "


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


def test_floor_strips_a_held_back_replacement_char():
    """The floor is measured on decodable text, not on raw token count.

    ``decode([0, 1])`` ends in a U+FFFD because the character is split across the
    window, so the floor is 2 ("ab"), not 3.  A stop string sitting right after the
    boundary must still be found; measuring the raw length would put the floor at 3
    and suppress it.
    """
    detok = IncrementalDetokenizer(FragmentTokenizer(), stop=["c"], min_tokens=2)

    assert detok._floor("abc", [0, 1, 2]) == 2
    assert detok._first_stop("abc", 2) == 2
    assert detok._first_stop("abc", 3) == -1  # what a raw len() would have produced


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


def test_prefix_stable_tokenizer_keeps_protecting_the_window():
    """The common-prefix floor must equal ``len(prefix)`` when the tokenizer is stable."""
    detok = IncrementalDetokenizer(StableTokenizer(), stop=["w4"], min_tokens=3)

    assert detok._floor_prefix is None
    detok.update([0, 1])
    # inside the window: everything is protected and no prefix decode has happened
    assert detok._floor_prefix is None
    # one character is held back so the stop string can never leak
    assert detok.emitted == "w3 w"

    detok.update([0, 1, 2, 3])
    assert detok._floor_prefix == "w3 w4 w5"
    # the stop is inside the protected window, so it still does not end the request
    assert not detok.finished_by_stop
    assert detok.emitted == "w3 w4 w5 w"

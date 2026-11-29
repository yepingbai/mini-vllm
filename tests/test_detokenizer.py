from mini_vllm.utils.detokenizer import IncrementalDetokenizer


def tokens_for(tokenizer, text):
    return tokenizer.encode(text, add_special_tokens=False)


def test_streams_text_incrementally(tokenizer):
    ids = tokens_for(tokenizer, "w3 w4 w5")
    detok = IncrementalDetokenizer(tokenizer, stop=[], skip_special_tokens=True)

    deltas = [detok.update(ids[: i + 1]) for i in range(len(ids))]
    assert "".join(deltas) == "w3 w4 w5"
    assert detok.emitted == "w3 w4 w5"
    assert not detok.finished_by_stop


def test_repeated_update_of_same_prefix_is_idempotent(tokenizer):
    ids = tokens_for(tokenizer, "w3 w4")
    detok = IncrementalDetokenizer(tokenizer, stop=[], skip_special_tokens=True)
    assert detok.update(ids) == "w3 w4"
    assert detok.update(ids) == ""


def test_stop_string_holds_back_partial_match(tokenizer):
    # "w3 w4 w5": with stop="w5" the stream must never leak "w5".
    ids = tokens_for(tokenizer, "w3 w4 w5 w6")
    detok = IncrementalDetokenizer(tokenizer, stop=["w5"], skip_special_tokens=True)

    streamed = ""
    for i in range(1, len(ids) + 1):
        streamed += detok.update(ids[:i])
        assert "w5" not in streamed
    assert streamed == "w3 w4 "
    assert detok.finished_by_stop


def test_stop_string_at_start_yields_empty_text(tokenizer):
    ids = tokens_for(tokenizer, "w3 w4")
    detok = IncrementalDetokenizer(tokenizer, stop=["w3"], skip_special_tokens=True)
    assert detok.update(ids) == ""
    assert detok.finished_by_stop


def test_no_stop_streams_everything(tokenizer):
    ids = tokens_for(tokenizer, "w3 w4 w5")
    detok = IncrementalDetokenizer(tokenizer, stop=None, skip_special_tokens=True)
    assert detok.update(ids) == "w3 w4 w5"
    assert detok.finalize(ids) == ""
    assert not detok.finished_by_stop


def test_finalize_flushes_held_back_suffix(tokenizer):
    ids = tokens_for(tokenizer, "w3 w4")
    # A stop string that is a suffix of the text would be held back forever.
    detok = IncrementalDetokenizer(tokenizer, stop=["zzz"], skip_special_tokens=True)
    streamed = detok.update(ids)
    rest = detok.finalize(ids)
    assert streamed + rest == "w3 w4"


def test_special_tokens_are_skipped(tokenizer):
    ids = [0] + tokens_for(tokenizer, "w3")
    detok = IncrementalDetokenizer(tokenizer, stop=[], skip_special_tokens=True)
    assert detok.update(ids).strip() == "w3"


def test_unicode_replacement_char_is_not_emitted_early(tokenizer):
    ids = tokens_for(tokenizer, "w3 w4")
    detok = IncrementalDetokenizer(tokenizer, stop=[], skip_special_tokens=True)
    # Simulate a token whose byte sequence is incomplete: the decoder returns a
    # trailing replacement character, which must be held back.
    text = detok.update(ids)
    assert not text.endswith("\ufffd")


class ByteLevelTokenizer:
    """Toy byte-level tokenizer: some tokens hold half of a UTF-8 character."""

    BYTES = {1: b"h", 2: b"e", 3: b"l", 4: b"o", 5: b"\xc3", 6: b"\xa9", 7: b" "}

    def decode(self, token_ids, skip_special_tokens=True):
        return b"".join(self.BYTES[i] for i in token_ids).decode("utf-8", errors="replace")


def test_incremental_decode_waits_for_split_utf8_character():
    tokenizer = ByteLevelTokenizer()
    detok = IncrementalDetokenizer(tokenizer, stop=[], skip_special_tokens=True)

    assert detok.update([1]) == "h"
    # "h" + the first byte of "é": the replacement character must not leak out.
    assert detok.update([1, 5]) == ""
    assert detok.update([1, 5, 6]) == "é"
    assert detok.update([1, 5, 6, 3, 3, 4]) == "llo"
    assert detok.finalize([1, 5, 6, 3, 3, 4]) == ""
    assert detok.emitted == "héllo"


def test_incremental_decode_handles_string_with_stop_across_tokens():
    tokenizer = ByteLevelTokenizer()
    # stop on "l" which arrives one token at a time
    detok = IncrementalDetokenizer(tokenizer, stop=["l"], skip_special_tokens=True)
    assert detok.update([1]) == "h"
    assert detok.update([1, 2]) == "e"
    assert detok.update([1, 2, 3]) == ""
    assert detok.finished_by_stop
    # Once frozen nothing more is emitted, even for later tokens.
    assert detok.update([1, 2, 3, 4]) == ""
    assert detok.finalize([1, 2, 3, 4]) == ""
    assert detok.emitted == "he"


class CountingTokenizer:
    def __init__(self, inner):
        self.inner = inner
        self.calls = 0
        self.decoded_ids = 0

    def decode(self, token_ids, skip_special_tokens=True):
        self.calls += 1
        self.decoded_ids += len(token_ids)
        return self.inner.decode(token_ids, skip_special_tokens=skip_special_tokens)


def test_incremental_decoding_avoids_redecoding_the_whole_completion(tokenizer):
    ids = tokenizer.encode(" ".join(f"w{i}" for i in range(3, 43)), add_special_tokens=False)
    assert len(ids) == 40

    counting = CountingTokenizer(tokenizer)
    detok = IncrementalDetokenizer(counting, stop=[], skip_special_tokens=True)
    streamed = ""
    for i in range(1, len(ids) + 1):
        streamed += detok.update(ids[:i])

    quadratic = len(ids) * (len(ids) + 1) // 2
    assert counting.decoded_ids < quadratic // 2
    assert counting.calls <= 2 * len(ids) + 2
    assert streamed == tokenizer.decode(ids, skip_special_tokens=True)


def test_finalize_is_idempotent(tokenizer):
    ids = tokenizer.encode("w3 w4 w5", add_special_tokens=False)
    detok = IncrementalDetokenizer(tokenizer, stop=[], skip_special_tokens=True)
    detok.update(ids)
    assert detok.finalize(ids) == ""
    assert detok.finalize(ids) == ""

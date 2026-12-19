"""A tokenizer that rewrites already-emitted text must not truncate the stream."""

from mini_vllm.utils.detokenizer import IncrementalDetokenizer


class _CleanupTokenizer:
    """Mimics HF ``clean_up_tokenization_spaces=True``: ``" ."`` decodes as ``"."``.

    The rewrite only becomes visible once the ``"."`` token arrives, so
    ``decode(["hello", " world", " "])`` really does end with a space and
    ``decode(["hello", " world", " ", "."])`` really does not. That makes the
    tokenizer non-prefix-stable across those two steps -- exactly the case the
    window heuristic refuses, forcing a full re-decode.
    """

    PIECES = {0: "hello", 1: " world", 2: " ", 3: ".", 4: " again", 5: "!"}

    def decode(self, token_ids, skip_special_tokens=False):
        return "".join(self.PIECES[i] for i in token_ids).replace(" .", ".")


class _PrefixStableTokenizer:
    """The ordinary case: every decode of a prefix is a prefix of the next."""

    PIECES = {0: "hello", 1: " world", 2: "."}

    def decode(self, token_ids, skip_special_tokens=False):
        return "".join(self.PIECES[i] for i in token_ids)


def _stream(tokenizer, ids, stop=None):
    detokenizer = IncrementalDetokenizer(tokenizer, stop=stop)
    emitted, deltas = "", []
    for n in range(1, len(ids) + 1):
        delta = detokenizer.update(ids[:n])
        deltas.append(delta)
        emitted += delta
    emitted += detokenizer.finalize(ids)
    return emitted, deltas, detokenizer


def test_rewritten_prefix_does_not_freeze_the_rest_of_the_completion():
    ids = [0, 1, 2, 3, 4]
    emitted, deltas, detokenizer = _stream(_CleanupTokenizer(), ids)
    full = _CleanupTokenizer().decode(ids)

    assert full == "hello world. again"
    # Pre-fix the stream stopped at "hello world ": rows 4 and 5 emitted "" and
    # the ". again" tail was gone for good, while the request still reported
    # `length`. Post-fix the tail survives. The stream may keep the one space
    # character the caller was already sent before the rewrite, which is why the
    # assertion is about the tail, not about an exact string match.
    assert emitted == "hello world " + ". again", emitted
    assert detokenizer.emitted == full
    assert deltas[-2:] == [".", " again"] or "".join(deltas[-2:]) == ". again"


def test_prefix_stable_tokenizer_stream_is_unchanged():
    emitted, deltas, detokenizer = _stream(_PrefixStableTokenizer(), [0, 1, 2])
    assert emitted == "hello world."
    assert deltas == ["hello", " world", "."]
    assert detokenizer.emitted == emitted


def test_rewrite_with_a_stop_string_still_truncates_at_the_stop():
    # The stop string is matched on the decoded text, including the rewritten
    # part, so " . again" -> ". again" must still be found at the right place.
    emitted, _, detokenizer = _stream(_CleanupTokenizer(), [0, 1, 2, 3, 4], stop=[" again"])
    assert detokenizer.finished_by_stop is True
    assert emitted == "hello world."


class _LeadingSpaceCleanupTokenizer:
    """A cleanup rewrite whose divergence sits at index 0 of the buffer.

    ``decode([0, 1])`` is ``"."`` because ``" ."`` cleans up to ``"."``, but the
    single-token decode ``decode([0])`` really is ``" "``. The common prefix
    between the new text and what was already emitted is therefore **empty**, so
    the resync has to start comparing at index 0. All the other rewrite cases in
    this file share a non-empty "hello world" prefix first, which is why a
    resync that skipped index 0 used to pass them and still lose this character.
    """

    PIECES = {0: " ", 1: ".", 2: " again"}

    def decode(self, token_ids, skip_special_tokens=False):
        return "".join(self.PIECES[i] for i in token_ids).replace(" .", ".")


def test_rewrite_at_position_zero_does_not_drop_the_first_character():
    ids = [0, 1, 2]
    emitted, deltas, detokenizer = _stream(_LeadingSpaceCleanupTokenizer(), ids)

    full = _LeadingSpaceCleanupTokenizer().decode(ids)
    assert full == ". again"
    # The space was already sent before the rewrite turned " ." into ".", so the
    # stream legitimately keeps it; the "." that arrives *with* the rewrite must
    # not be swallowed along with it.
    assert "." in deltas[1], deltas
    assert emitted == " . again", emitted
    assert detokenizer.emitted == full

"""Incremental detokenization with stop-string handling.

A step of the engine appends one token and streaming clients want only the new
text. Decoding the whole completion on every step is quadratic, so this class
decodes incrementally: each update decodes only a small context window (the last
few committed tokens plus the new ones) and appends the difference. Three details
keep the deltas safe:

* decoding a token alone can differ from decoding it in context (leading spaces,
  sentence-piece markers), so the window result is only trusted if it starts with
  the independently decoded context; otherwise the class falls back to a full
  re-decode;
* a trailing ``\\ufffd`` (a multi-byte character split across tokens) is held
  back until the character is complete;
* when stop strings are used, the last ``max(len(stop)) - 1`` characters are held
  back so a stop string is never emitted by accident.
"""

_REPLACEMENT_CHAR = "\ufffd"

#: How many already-emitted tokens are re-decoded to keep the boundary exact.
CONTEXT_TOKENS = 4


class IncrementalDetokenizer:
    def __init__(
        self,
        tokenizer,
        stop: list[str] | None = None,
        skip_special_tokens: bool = True,
        min_tokens: int = 0,
        stop_token_ids: list[int] | None = None,
    ):
        self.tokenizer = tokenizer
        self.stop = list(stop or [])
        self.skip_special_tokens = skip_special_tokens
        #: ``min_tokens`` completion tokens must be generated before a *string*
        #: stop may cut the request short.  Token-id stops are gated in
        #: ``Scheduler._finish_reason`` and ``ModelRunner.prepare_bans``; without
        #: the same guard here a stop string in the model's first few tokens
        #: ended a ``min_tokens=20`` request after two.
        self.min_tokens = int(min_tokens or 0)
        #: ``stop_token_ids`` are decoded like ordinary tokens by the tokenizer,
        #: so without this the stop token's own text ("###", "\n\n", "```") is
        #: part of the returned completion, while the *same* stop written as a
        #: ``stop`` string is trimmed.  The id alone is not proof of a stop: the
        #: scheduler checks ``max_tokens``/``max_model_len`` *before*
        #: ``stop_token_ids``, so a length-limited request can also end on a
        #: configured stop id.  Trimming is therefore gated on the finish
        #: ``reason`` handed to ``finalize`` (``"stop"`` only).
        self.stop_token_ids = set(int(t) for t in (stop_token_ids or []))
        #: ``decode(completion_token_ids[:min_tokens])``, decoded once per request
        #: and *in isolation*; the offset that protects is recomputed from it on
        #: every step (never touched on the ``min_tokens == 0`` path)
        self._floor_prefix: str | None = None
        #: agreement length cached from the previous ``_floor`` call.  ``_text``
        #: only ever grows by appending, so this never has to shrink; it is
        #: reset wherever ``_text`` is rewritten instead of extended.
        self._floor_len: int | None = None
        self._holdback = max(max((len(s) for s in self.stop), default=0) - 1, 0)
        #: text already handed to the caller
        self.emitted = ""
        #: True once a stop string has been seen
        self.finished_by_stop = False
        #: text decoded so far (may include characters still held back)
        self._text = ""
        #: how many of the incoming token ids are already folded into ``_text``
        self._committed = 0
        self._frozen = False

    def decode(self, token_ids: list[int]) -> str:
        return self.tokenizer.decode(token_ids, skip_special_tokens=self.skip_special_tokens)

    # ------------------------------------------------------------------ internals
    def _floor(self, text: str, token_ids: list[int]) -> int:
        """Character offset below which a stop string may not end the request.

        The search starts *at* the floor rather than looking for the earliest
        match anywhere and rejecting it: a match inside the protected window must
        not shadow a later legal one, which is what a filter-the-minimum gate
        does (the request then never stops at all).
        """
        if self.min_tokens <= 0:
            return 0
        if len(token_ids) < self.min_tokens:
            # Nothing has been generated past the window yet, so the whole text
            # is protected: ``text.find(s, len(text))`` can only match at the
            # very end, which no non-empty stop string does.
            return len(text)
        if self._floor_prefix is None:
            self._floor_prefix = self.decode(token_ids[: self.min_tokens]).rstrip(_REPLACEMENT_CHAR)
            self._floor_len = None
        # ``_floor_prefix`` is decoded *in isolation*, but the search runs on
        # ``text``, which is accumulated from context windows. A tokenizer that
        # rewrites text at the boundary (``clean_up_tokenization_spaces`` turns
        # ``" ."`` into ``"."``) can make the isolated decode *longer* than the
        # same span inside the real text. Taking ``len(prefix)`` would then point
        # past a stop string that a token after the window produced, suppressing
        # a legal stop for the rest of the request -- and the offset has to be
        # recomputed as ``text`` grows, because the divergence only appears when
        # the rewriting token arrives. Only the characters the two decodings
        # agree on are protected, so the floor is their common prefix. On a
        # prefix-stable tokenizer ``prefix`` is a prefix of ``text``, so this is
        # exactly ``len(prefix)``.
        # ``text`` is rewritten only in ``_commit``'s full re-decode fallback,
        # which resets ``_floor_len``; every other update appends to it, so the
        # agreement length is non-decreasing and the scan can resume instead of
        # restarting.  Recomputing from zero made this O(min_tokens) per token,
        # which dominated constrained-request latency (0.78 ms/step at
        # ``min_tokens=2048``) for a value that never had to shrink.
        limit = min(len(self._floor_prefix), len(text))
        floor = 0
        if text is self._text and self._floor_len is not None:
            floor = min(self._floor_len, limit)
        while floor < limit and self._floor_prefix[floor] == text[floor]:
            floor += 1
        if text is self._text:
            self._floor_len = floor
        return floor

    def _first_stop(self, text: str, floor: int = 0, not_before: int = 0) -> int:
        """Leftmost stop string that is allowed to end the request.

        ``floor`` is ``_floor``'s end-based boundary: a stop string may not
        *end* at or below it, which is not the same as starting at or below it.
        A stop that begins inside the protected window and continues past the
        floor straddled the old ``text.find(s, floor)`` test -- its start was
        below the floor, so it was never found, and its end was past the floor,
        so it was not the documented "wholly inside" pass-over either.  The
        request then never stopped, served the stop string to the client and
        ran to ``max_tokens`` with ``finish_reason="length"``.  Scanning from
        ``floor - (len(s) - 1)`` and requiring ``p + len(s) > floor`` fixes the
        straddle while keeping ``floor == 0`` (the ``min_tokens == 0`` path) and
        the wholly-inside pass-over byte-identical.
        """
        best = -1
        for stop in self.stop:
            if not stop:
                continue
            p = text.find(stop, max(not_before, floor - (len(stop) - 1)))
            if p < 0 or p + len(stop) <= floor:
                continue
            if best < 0 or p < best:
                best = p
        return best

    def _safe_prefix(self, text: str) -> str:
        # The partial-character strip decides how much of ``text`` is emittable
        # at all; the stop holdback is then charged to *that* end.  Charging it
        # to ``len(text)`` instead spent one holdback character on the U+FFFD
        # that is not being emitted, releasing one real character too many --
        # the first character of a stop string whose earlier characters were
        # still held.  With no trailing U+FFFD the two arithmetics are equal.
        end = len(text)
        if text.endswith(_REPLACEMENT_CHAR):
            end = len(text.rstrip(_REPLACEMENT_CHAR))
        if self._holdback:
            end = max(0, end - self._holdback)
        return text[:end]

    def _decode_pending(self, token_ids: list[int]) -> str | None:
        """Decode the tokens past ``_committed``, anchored on a context window.

        Returns ``None`` when the tokenizer is not prefix-stable for this window,
        which tells the caller to re-decode the whole sequence instead.
        """
        new_ids = token_ids[self._committed :]
        if not new_ids:
            return ""
        if self._committed == 0:
            return self.decode(new_ids)

        start = max(0, self._committed - CONTEXT_TOKENS)
        context_ids = token_ids[start : self._committed]
        context_text = self.decode(context_ids)
        if not self._text.endswith(context_text):
            return None
        window_text = self.decode(context_ids + new_ids)
        if not window_text.startswith(context_text):
            return None
        return window_text[len(context_text) :]

    def _commit(self, token_ids: list[int], final: bool) -> None:
        if len(token_ids) <= self._committed:
            return
        text = self._decode_pending(token_ids)
        if text is None:  # pragma: no cover - tokenizer dependent fallback
            self._text = self.decode(token_ids)
            # ``_text`` was replaced rather than extended: the cached agreement
            # length may point past a character this decoding changed.
            self._floor_len = None
            self._committed = len(token_ids)
            return
        if not final and text.endswith(_REPLACEMENT_CHAR):
            # An incomplete multi-byte character: retry once more tokens arrive.
            return
        self._text += text
        self._committed = len(token_ids)

    def _emit(self, text: str) -> str:
        if text.startswith(self.emitted):
            delta = text[len(self.emitted) :]
        else:
            # The tokenizer rewrote text we already emitted: ``decode(["a", " ."])``
            # is ``"a."`` while ``decode(["a", " "])`` is ``"a "``, so a later
            # token can change an earlier one. Skipping only the diverged
            # character and resyncing keeps the rest of the completion; freezing
            # at the old value instead would drop everything from here on.
            common = 0
            while common < min(len(text), len(self.emitted)) and text[common] == self.emitted[common]:
                common += 1
            delta = text[common:]
        self.emitted = text
        return delta

    # --------------------------------------------------------------------- public
    def update(self, token_ids: list[int]) -> str:
        """Return the newly available text for the current token list."""
        if self._frozen:
            return ""
        # A trailing stop *token id* may have ended the request on this very
        # step, but the caller learns the finish reason only afterwards.  Do not
        # fold it into the stream: on a stop the text would leak as a delta
        # (``"The answer is###"``), on a length finish it is ordinary content.
        # Withholding is provisional and self-healing: the next ``update`` (or
        # ``finalize``) passes the full list and commits the held token, so a
        # legitimate token is delayed by at most one step and is never lost.
        pending = token_ids[:-1] if (self.stop_token_ids and token_ids and token_ids[-1] in self.stop_token_ids) else token_ids
        self._commit(pending, final=False)
        if self.stop:
            index = self._first_stop(self._text, self._floor(self._text, pending))
            if index >= 0:
                self._frozen = True
                self.finished_by_stop = True
                return self._emit(self._text[:index])
        return self._emit(self._safe_prefix(self._text))

    def finalize(self, token_ids: list[int], reason: str | None = None) -> str:
        """Flush everything left, honouring a stop string if present.

        ``reason`` is the engine's finish reason (``"stop"``, ``"length"``,
        ``"abort"``, ...).  A trailing stop *token id* is trimmed only when the
        request actually stopped on it; a length limit can land on the same id,
        and there the token is ordinary content that must be kept.  ``None``
        keeps the legacy trim for callers that cannot know the reason.
        """
        if self._frozen:
            return ""
        self._commit(token_ids, final=True)
        text = self._text
        # A stop *token id* has no string form to search for: the id itself is
        # the marker.  Decode the sequence without it (a stop id that ends the
        # request must not contribute text, mirroring the ``stop`` string path);
        # only the tail is removed, so the rest of the completion is unchanged.
        # Gated on the reason: ``_finish_reason`` checks the length limit first,
        # so ``"length"`` + trailing stop id is a length finish, not a stop.
        if (
            self.stop_token_ids
            and token_ids
            and token_ids[-1] in self.stop_token_ids
            and not self.finished_by_stop
            and reason in (None, "stop")
        ):
            trimmed = self.decode(token_ids[:-1]).rstrip(_REPLACEMENT_CHAR)
            if not text.startswith(trimmed):
                # ``text`` was grown from context-window appends, so it is not
                # the same decoding as ``trimmed``: when the window was not
                # prefix-stable, ``_decode_pending`` already replaced the buffer
                # with a full re-decode, and a tokenizer that rewrites an
                # earlier character (``decode(["a", " "])`` is ``"a "`` but
                # ``decode(["a", " ", "."])`` is ``"a."``) makes the test
                # below compare two different decodings and silently skip the
                # trim, serving the stop token's own text.  Resync to the
                # authoritative decoding first; ``_emit`` reports the difference
                # against what was already emitted.
                text = self.decode(token_ids)
            if text.startswith(trimmed):
                text = trimmed
            else:
                # The tokenizer still disagrees: keep only the text both
                # decodings agree on, which is where the stop id's own text
                # begins, mirroring the unconditional ``stop`` string cut.
                common = 0
                while common < min(len(text), len(trimmed)) and text[common] == trimmed[common]:
                    common += 1
                text = text[:common]
        if self.stop:
            # A request that finished for another reason (length, max_model_len)
            # before reaching ``min_tokens`` cannot satisfy the window, so a stop
            # string inside it is still a boundary.
            # The cut is only legal while it removes text the caller has not seen
            # yet.  ``update`` holds back at most ``len(stop) - 1`` characters,
            # so the stop's first character was delivered; cutting behind
            # ``self.emitted`` would hand the client a delta stream longer than
            # the final text and relabel a ``length``/``abort`` as ``"stop"``.
            # A match behind ``self.emitted`` is therefore *passed over*, never
            # used to veto the search: it can coexist with a second, still
            # unstreamed stop that is a legal cut, and taking the global
            # leftmost match would then serve that stop string to the client.
            # ``update`` already searches from its floor for the same reason.
            floor = self._floor(text, token_ids) if len(token_ids) >= self.min_tokens else 0
            index = self._first_stop(text, floor, len(self.emitted))
            if index >= 0:
                text = text[:index]
                self.finished_by_stop = True
        self._frozen = True
        return self._emit(text.rstrip(_REPLACEMENT_CHAR))

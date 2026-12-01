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

        ``min_tokens`` is a *delay*, not a veto.  While fewer than ``min_tokens``
        completion tokens exist, nothing may stop the request; once the window is
        satisfied every occurrence of a stop string is honoured -- including one
        that *started* inside the window.  Making the search start at the end of
        the window instead suppressed such an occurrence forever: the client's
        stop string came back as ordinary completion text and the request ran on
        to ``max_tokens``, which contradicts ``README.md`` ("stop ... 不会出现在
        输出里") and the OpenAI contract.

        The offset is still ``len(text)`` inside the window, because
        ``text.find(s, len(text))`` can only match at the very end, which no
        non-empty stop string does.
        """
        if self.min_tokens <= 0:
            return 0
        if len(token_ids) < self.min_tokens:
            return len(text)
        return 0

    def _first_stop(self, text: str, floor: int = 0) -> int:
        positions = [p for p in (text.find(s, floor) for s in self.stop if s) if p >= 0]
        return min(positions) if positions else -1

    def _safe_prefix(self, text: str) -> str:
        end = len(text)
        if text.endswith(_REPLACEMENT_CHAR):
            end = len(text.rstrip(_REPLACEMENT_CHAR))
        if self._holdback:
            end = max(0, min(end, len(text) - self._holdback))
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
            floor = self._floor(self._text, pending)
            index = self._first_stop(self._text, floor)
            if index >= 0:
                self._frozen = True
                self.finished_by_stop = True
                return self._emit(self._text[:index])
            if floor:
                # Still inside the window: the request may not finish yet, but an
                # occurrence that already started must not be *partially*
                # emitted either.  The holdback only covers ``len(stop) - 1``
                # characters, so a stop deep inside the window would otherwise
                # stream its first characters and then finish with a shorter
                # final body -- the client would receive a fragment of its own
                # stop sequence.  Cap the streaming prefix at the match instead;
                # the occurrence is honoured (same index) once the window is met.
                index = self._first_stop(self._text, 0)
                if index >= 0:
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
            if text.startswith(trimmed):
                text = trimmed
        if self.stop:
            # A request that finished for another reason (length, max_model_len)
            # before reaching ``min_tokens`` keeps the legacy truncation: the
            # window can never be satisfied, and the client should still not see
            # text past the stop string.
            floor = self._floor(text, token_ids) if len(token_ids) >= self.min_tokens else 0
            index = self._first_stop(text, floor)
            if index >= 0:
                text = text[:index]
                self.finished_by_stop = True
        self._frozen = True
        return self._emit(text.rstrip(_REPLACEMENT_CHAR))

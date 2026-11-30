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
    def __init__(self, tokenizer, stop: list[str] | None = None, skip_special_tokens: bool = True):
        self.tokenizer = tokenizer
        self.stop = list(stop or [])
        self.skip_special_tokens = skip_special_tokens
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
    def _first_stop(self, text: str) -> int:
        positions = [text.find(s) for s in self.stop if s and s in text]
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
        self._commit(token_ids, final=False)
        if self.stop:
            index = self._first_stop(self._text)
            if index >= 0:
                self._frozen = True
                self.finished_by_stop = True
                return self._emit(self._text[:index])
        return self._emit(self._safe_prefix(self._text))

    def finalize(self, token_ids: list[int]) -> str:
        """Flush everything left, honouring a stop string if present."""
        if self._frozen:
            return ""
        self._commit(token_ids, final=True)
        text = self._text
        if self.stop:
            index = self._first_stop(text)
            if index >= 0:
                text = text[:index]
                self.finished_by_stop = True
        self._frozen = True
        return self._emit(text.rstrip(_REPLACEMENT_CHAR))

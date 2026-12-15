"""OpenAI-compatible request/response schemas (pydantic v2)."""

from typing import Any

from pydantic import BaseModel, Field

# Unknown fields are allowed everywhere: OpenAI clients send plenty of
# parameters we do not implement (``presence_penalty``, ``logit_bias``, ...).
_LENIENT = {"extra": "allow"}


class CompletionRequest(BaseModel):
    model: str | None = None
    prompt: str | list[str] | list[int] | list[list[int]]
    max_tokens: int | None = Field(default=None, ge=1)
    temperature: float = Field(default=1.0, ge=0.0)
    top_p: float = Field(default=1.0, gt=0.0, le=1.0)
    top_k: int = -1
    min_tokens: int = Field(default=0, ge=0)
    repetition_penalty: float = Field(default=1.0, gt=0.0)
    seed: int | None = Field(default=None, ge=0, le=2**63 - 1)
    n: int = Field(default=1, ge=1, le=8)  # candidates generated per prompt
    stream: bool = False
    stop: str | list[str] | None = None
    stop_token_ids: list[int] | None = None
    ignore_eos: bool = False
    skip_special_tokens: bool = True
    stream_options: dict[str, Any] | None = None

    model_config = _LENIENT


class ChatMessage(BaseModel):
    role: str
    content: str | list[dict[str, Any]] | None = None
    name: str | None = None

    model_config = _LENIENT

    #: Content-part types that carry text this engine can serve.  Anything else
    #: (``image_url``, ``input_audio``, ``file``, ...) has no serving path here,
    #: so it is refused by name instead of being dropped.
    _TEXT_PART_TYPES = (None, "text", "input_text")

    def text(self) -> str:
        """Flatten OpenAI's ``content`` (string or content-part list) to text.

        Total over the shapes the schema accepts: every part either contributes
        a ``str`` or is refused with a ``ValueError`` that the server's existing
        handler turns into a documented 400.  Dropping a part silently used to
        answer an image-only request 200 from an empty user turn -- a fabricated
        answer indistinguishable from a good one -- and a truthy non-``str``
        ``text`` used to reach ``"".join`` and surface as a 500 instead.
        """
        if self.content is None:
            return ""
        if isinstance(self.content, str):
            return self.content
        parts: list[str] = []
        for index, part in enumerate(self.content):
            if not isinstance(part, dict):
                raise ValueError(
                    f"messages content part {index} must be an object, got {type(part).__name__}"
                )
            kind = part.get("type")
            if kind not in self._TEXT_PART_TYPES:
                raise ValueError(
                    f"messages content part {index} has unsupported type {kind!r}: this server serves text only"
                )
            chunk = part.get("text")
            if chunk is None:
                # An absent or null text is an empty part, not a malformed one.
                continue
            if not isinstance(chunk, str):
                raise ValueError(
                    f"messages content part {index} (type {kind!r}) has non-string text "
                    f"of type {type(chunk).__name__}"
                )
            parts.append(chunk)
        return "".join(parts)


class ChatCompletionRequest(BaseModel):
    model: str | None = None
    messages: list[ChatMessage]
    max_tokens: int | None = Field(default=None, ge=1)
    max_completion_tokens: int | None = Field(default=None, ge=1)
    temperature: float = Field(default=1.0, ge=0.0)
    top_p: float = Field(default=1.0, gt=0.0, le=1.0)
    top_k: int = -1
    min_tokens: int = Field(default=0, ge=0)
    repetition_penalty: float = Field(default=1.0, gt=0.0)
    seed: int | None = Field(default=None, ge=0, le=2**63 - 1)
    n: int = Field(default=1, ge=1, le=8)
    stream: bool = False
    stop: str | list[str] | None = None
    stop_token_ids: list[int] | None = None
    ignore_eos: bool = False
    skip_special_tokens: bool = True
    stream_options: dict[str, Any] | None = None
    # Forwarded to tokenizer.apply_chat_template, e.g. {"enable_thinking": False}.
    chat_template_kwargs: dict[str, Any] | None = None

    model_config = _LENIENT

    @property
    def effective_max_tokens(self) -> int | None:
        return self.max_completion_tokens or self.max_tokens


class TokenizeRequest(BaseModel):
    model: str | None = None
    prompt: str | list[str]
    add_special_tokens: bool = True

    model_config = _LENIENT


class DetokenizeRequest(BaseModel):
    model: str | None = None
    tokens: list[int]
    skip_special_tokens: bool = True

    model_config = _LENIENT


class Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

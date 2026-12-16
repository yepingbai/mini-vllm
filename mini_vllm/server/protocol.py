"""OpenAI-compatible request/response schemas (pydantic v2)."""

from typing import Any

from pydantic import BaseModel, Field, field_validator

# Unknown fields are allowed everywhere: OpenAI clients send plenty of
# parameters we do not implement (``presence_penalty``, ``logit_bias``, ...).
_LENIENT = {"extra": "allow"}


def _refuse_token_id(value: Any, where: str) -> None:
    """Refuse anything but a non-bool integer in a prompt token-id list.

    ``list[int]`` in lax mode rewrites ``1.0`` and ``True`` to ``1``, so the
    caller's value is gone before any route code sees it: ``[1.0, 2.0]`` is
    served as ``[1, 2]`` and ``[True, False]`` as ``[1, 0]``.  The engine
    refuses the same float id ("prompt token id 1.0 (float) is not an
    integer"), so silence here would give one value two answers depending on
    the transport.  Raise where the payload is still the caller's.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(
            f"prompt token ids must be integers; got {value!r} "
            f"({type(value).__name__}) at {where}"
        )


def _check_token_ids(ids: list, prefix: str = "") -> None:
    for index, item in enumerate(ids):
        _refuse_token_id(item, f"{prefix}[{index}]")


def _strict_prompt_token_ids(value: Any) -> Any:
    """Validator body for ``prompt``: keep int ids exact, leave text alone.

    Only a JSON array of ids (flat, or one member of a batch) is inspected; a
    string, a list of strings and anything the union will reject on its own are
    passed through untouched, so this never changes which *legitimate*
    spellings are accepted -- it only removes the silent coercions.
    """
    if not isinstance(value, list) or not value:
        return value
    if all(isinstance(item, str) for item in value):
        return value  # list[str] prompt batch, not token ids
    if any(isinstance(item, (list, tuple)) for item in value):
        for batch_index, member in enumerate(value):
            if isinstance(member, list):
                _check_token_ids(member, f"[{batch_index}]")
        return value
    _check_token_ids(value)
    return value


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

    @field_validator("prompt", mode="before")
    @classmethod
    def _prompt_ids_are_integers(cls, value: Any) -> Any:
        return _strict_prompt_token_ids(value)


class ChatMessage(BaseModel):
    role: str
    content: str | list[dict[str, Any]] | None = None
    name: str | None = None

    model_config = _LENIENT

    def text(self) -> str:
        """Flatten OpenAI's ``content`` (string or content-part list) to text."""
        if self.content is None:
            return ""
        if isinstance(self.content, str):
            return self.content
        parts: list[str] = []
        for part in self.content:
            if isinstance(part, dict) and part.get("type") in (None, "text"):
                parts.append(part.get("text", "") or "")
            elif isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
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

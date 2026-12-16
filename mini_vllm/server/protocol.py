"""OpenAI-compatible request/response schemas (pydantic v2)."""

import numbers
from typing import Any

from pydantic import BaseModel, Field, field_validator

# Unknown fields are allowed everywhere: OpenAI clients send plenty of
# parameters we do not implement (``presence_penalty``, ``logit_bias``, ...).
_LENIENT = {"extra": "allow"}


def _refuse_stop_token_id(value: Any, where: str) -> None:
    """Raise the one message both ``stop_token_ids`` fields use."""
    raise ValueError(
        f"stop_token_ids entries must be integers; got {value!r} "
        f"({type(value).__name__}) at {where}"
    )


def _strict_stop_token_ids(value: Any) -> Any:
    """Refuse a ``stop_token_ids`` entry that lax mode would silently rewrite.

    ``list[int]`` is parsed in lax mode, so ``[True]`` becomes ``[1]``,
    ``["5"]`` becomes ``[5]`` and ``[5.0]`` becomes ``[5]`` *before* any route
    code runs.  The caller would then be stopped on an id it never named, and
    the engine's own guard (``sampling_params.py``: "stop_token_ids entries must
    be integers") can never fire because it is only ever handed the rewritten
    ints.  This validator runs in ``before`` mode, i.e. on the wire values.

    Anything that is not a non-bool ``numbers.Integral`` is refused, and the
    message names the value, its type and its index.  ``numpy`` integers are
    ``Integral`` and keep working; integers are left untouched for pydantic.
    """
    if value is None or not isinstance(value, (list, tuple)):
        # Not a list: let pydantic report the shape error in its own words.
        return value
    for index, entry in enumerate(value):
        if isinstance(entry, bool) or not isinstance(entry, numbers.Integral):
            _refuse_stop_token_id(entry, f"[{index}]")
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

    @field_validator("stop_token_ids", mode="before")
    @classmethod
    def _stop_ids_are_integers(cls, value: Any) -> Any:
        return _strict_stop_token_ids(value)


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

    @field_validator("stop_token_ids", mode="before")
    @classmethod
    def _stop_ids_are_integers(cls, value: Any) -> Any:
        return _strict_stop_token_ids(value)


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

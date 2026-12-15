"""OpenAI-compatible request/response schemas (pydantic v2)."""

from typing import Any

from pydantic import BaseModel, Field, StrictInt

# Unknown fields are allowed everywhere: OpenAI clients send plenty of
# parameters we do not implement (``presence_penalty``, ``logit_bias``, ...).
_LENIENT = {"extra": "allow"}

# Token ids are strict on purpose.  ``SamplingParams`` refuses a bool or a str
# entry in ``stop_token_ids`` because both have an obvious integer reading, and
# stopping on token 1 -- or embedding ids 1/0 from a tokenized prompt of
# booleans -- is a condition the caller never asked for, reported as a 200.
# That refusal is unreachable from HTTP while the schema says ``list[int]``:
# pydantic's lax mode rewrites ``True`` to ``1`` and ``"7"`` to ``7`` first, so
# the schema is the only door that can still refuse the payload.  Text prompts
# keep accepting strings (``list[str]`` arm); only token-id arms are strict.
_TOKEN_IDS = StrictInt


class CompletionRequest(BaseModel):
    model: str | None = None
    prompt: str | list[str] | list[_TOKEN_IDS] | list[list[_TOKEN_IDS]]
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
    stop_token_ids: list[_TOKEN_IDS] | None = None
    ignore_eos: bool = False
    skip_special_tokens: bool = True
    stream_options: dict[str, Any] | None = None

    model_config = _LENIENT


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
    stop_token_ids: list[_TOKEN_IDS] | None = None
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
    tokens: list[_TOKEN_IDS]
    skip_special_tokens: bool = True

    model_config = _LENIENT


class Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

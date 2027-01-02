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
    # Declared only so that ``echo: true`` can be *refused* rather than silently
    # swallowed by ``extra="allow"`` (see ``_refuse_unsupported_echo``).  It is
    # never acted on: this server does not implement echo.
    echo: bool = False
    # Declared only so that a non-empty ``suffix`` can be *refused* rather than
    # silently swallowed by ``extra="allow"`` (see ``_refuse_unsupported_suffix``).
    # It is never acted on: this server does not implement fill-in-the-middle.
    suffix: str | list[str] | None = None
    # Declared only so that a non-empty ``logit_bias`` can be *refused* rather
    # than silently swallowed by ``extra="allow"`` (see
    # ``_refuse_unsupported_logit_bias``).  It is never acted on: this server has
    # no logits processor, so no bias can be honoured.
    logit_bias: dict[str, float] | None = None
    # Declared only so that ``logprobs`` can be *refused* rather than silently
    # swallowed by ``extra="allow"`` (see ``_refuse_unsupported_logprobs``).
    # ``Any`` on purpose: pydantic would coerce ``"2"`` to ``2`` and a bool to an
    # int, so a typed field would turn a refusal into a 422 for junk values.
    logprobs: Any = None

    model_config = _LENIENT


class ChatMessage(BaseModel):
    role: str
    content: str | list[dict[str, Any]] | None = None
    name: str | None = None
    # Declared only so that a message carrying tool state can be *refused*
    # rather than silently flattened (see ``_refuse_unsupported_tools``).  They
    # are never acted on: this server does not implement tool calling.
    tool_calls: list[dict[str, Any]] | None = None
    tool_call_id: str | None = None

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
    # Declared only so that an OpenAI tool-calling request can be *refused*
    # rather than silently answered without its tools (see
    # ``_refuse_unsupported_tools``).  They are never acted on: this server does
    # not implement tool calling, and the template's ``{%- if tools %}`` branch
    # is unreachable because ``_apply_chat_template`` passes role/content only.
    tools: list[dict[str, Any]] | None = None
    tool_choice: Any = None
    parallel_tool_calls: bool | None = None
    functions: list[dict[str, Any]] | None = None
    function_call: Any = None
    # Declared only so that a non-empty ``logit_bias`` can be *refused* rather
    # than silently swallowed by ``extra="allow"`` (see
    # ``_refuse_unsupported_logit_bias``); same contract as the completion model.
    logit_bias: dict[str, float] | None = None
    # Declared only so that ``logprobs``/``top_logprobs`` can be *refused* rather
    # than silently swallowed (see ``_refuse_unsupported_logprobs``); same
    # ``Any`` contract as the completion model.
    logprobs: Any = None
    top_logprobs: Any = None
    # Declared only so that ``response_format`` can be *refused* rather than
    # silently swallowed by ``extra="allow"`` (see
    # ``_refuse_unsupported_response_format``); same ``Any`` contract as
    # ``logprobs`` above, so a junk value is refused with the same 400 instead
    # of being coerced (or rejected as a 422) by the model.
    response_format: Any = None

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

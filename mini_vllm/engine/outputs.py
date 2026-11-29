"""Output objects shared by the engine, the async wrapper and the API server."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from mini_vllm.engine.sequence import Sequence


@dataclass
class StepOutput:
    """What happened to one sequence during one engine step."""

    seq: "Sequence"
    token_id: int | None  # None while a chunked prefill is still running
    finished: bool
    finish_reason: str | None  # "stop" | "length" | "abort"


@dataclass
class CompletionOutput:
    index: int = 0
    #: full text generated so far
    text: str = ""
    token_ids: list[int] = field(default_factory=list)
    finish_reason: str | None = None
    #: text produced by the latest step (streaming helper)
    delta: str = ""


@dataclass
class UsageInfo:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


@dataclass
class RequestOutput:
    request_id: str
    prompt: str | list[int] | None
    prompt_token_ids: list[int]
    outputs: list[CompletionOutput]
    finished: bool
    usage: UsageInfo | None = None

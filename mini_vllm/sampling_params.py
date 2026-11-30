"""Per-request sampling configuration."""

from dataclasses import dataclass, field


@dataclass(slots=True)
class SamplingParams:
    """Sampling parameters for one request.

    ``temperature == 0`` means greedy decoding (the argmax token is taken and
    ``top_k``/``top_p`` are ignored). ``repetition_penalty > 1`` shrinks the logits
    of tokens already present in the sequence (prompt + generated), CTRL-style.
    """

    temperature: float = 1.0
    max_tokens: int = 64
    min_tokens: int = 0
    top_k: int = -1
    top_p: float = 1.0
    repetition_penalty: float = 1.0
    ignore_eos: bool = False
    stop: list[str] | str | None = None
    stop_token_ids: list[int] = field(default_factory=list)
    skip_special_tokens: bool = True

    def __post_init__(self):
        if self.temperature < 0:
            raise ValueError("temperature must be >= 0")
        if not 0 < self.top_p <= 1.0:
            raise ValueError("top_p must be in (0, 1]")
        # vLLM prefers ``0`` for "disabled" and quietly accepts ``-1``; the
        # sampler kernel already treats every ``top_k <= 0`` as "keep the whole
        # row", so normalise the spelling instead of rejecting it at the door.
        if self.top_k == 0:
            self.top_k = -1
        if self.top_k < -1:
            raise ValueError("top_k must be -1/0 (disabled) or a positive integer")
        if self.repetition_penalty <= 0:
            raise ValueError("repetition_penalty must be > 0")
        if self.max_tokens < 1:
            raise ValueError("max_tokens must be >= 1")
        if self.min_tokens < 0 or self.min_tokens > self.max_tokens:
            raise ValueError("min_tokens must be in [0, max_tokens]")

        if isinstance(self.stop, str):
            self.stop = [self.stop]
        # Empty stop strings would match immediately at position 0; drop them.
        self.stop = [s for s in (self.stop or []) if s]
        self.stop_token_ids = [int(t) for t in (self.stop_token_ids or [])]

    @property
    def greedy(self) -> bool:
        return self.temperature <= 1e-5

    @property
    def max_stop_len(self) -> int:
        return max((len(s) for s in self.stop), default=0)

"""Per-request sampling configuration."""

import math
import numbers
from dataclasses import dataclass, field

_MAX_SEED = 2**63 - 1
# ``top_k`` is materialised as a per-row int32 tensor: ``ModelRunner.prepare_sample``
# builds it with ``_to_device([p.top_k ...], torch.int32)`` and ``torch.tensor``
# raises ``value cannot be converted to type int32 without overflow`` for anything
# larger.  That raise happens inside ``ModelRunner.run``, i.e. *after*
# ``Scheduler.schedule`` already allocated the step's KV blocks, so the sequence
# stays in ``Scheduler.running`` with its blocks charged and every later step --
# including one for an unrelated healthy request -- re-raises on the same row:
# a single schema-legal request permanently bricks the engine.  Any ``top_k`` at
# or above the vocabulary already means "keep the whole row", so the bound
# refuses nothing the sampler could have honoured.
_MAX_TOP_K = 2**31 - 1
# ``stop``/``stop_token_ids`` are the cheapest fields in the schema to make
# expensive: their cost is *per generated token*, not per request.  Nothing
# refused a long list, and every length-N entry is re-scanned by three different
# hot paths -- a linear ``token_id in params.stop_token_ids`` on every step
# (``Scheduler._finish_reason``), a ``set(params.stop_token_ids)`` rebuild per row
# per step (``ModelRunner.prepare_bans``), and one ``str.find`` per stop string
# over the accumulated text per token (``Detokenizer._first_stop``).  Measured on
# this tree: 8.5 ms/token at N=1e6 for the list scan alone, 85 ms/step for the
# set rebuild with ``min_tokens=5``, and ~270 ms/token for the detokenizer.  The
# field arrives straight off the wire on both ``/v1/completions`` and
# ``/v1/chat/completions``, so any client can turn one small JSON body into a
# permanent throughput collapse.  The bounds are the documented OpenAI behaviour
# ("up to 4 sequences" for ``stop``) plus generous headroom for the id list; the
# cap is checked *after* the empty-string filter, so whitespace-only entries
# cannot be used to trip it.
_MAX_STOP_SEQUENCES = 4
_MAX_STOP_TOKEN_IDS = 128


def _require_finite(name: str, value: float) -> None:
    """Refuse ``NaN``/``inf`` by name instead of letting a range check miss it.

    Every comparison against ``NaN`` is false, so ``if value < 0`` and ``if value
    <= 0`` both *accept* it, and ``+inf`` passes the same "not too small" tests.
    A NaN temperature does not degrade one request: the sampler divides the
    logits by it, the all-NaN probabilities are scrubbed to zeros, and
    ``torch.multinomial`` raises ``invalid multinomial distribution`` -- after
    :meth:`Scheduler.schedule` already allocated the step's KV blocks, so the
    sequence stays resident and the async engine goes fatal.  ``inf`` is the same
    unchecked input (``json.loads`` turns an HTTP ``1e400`` into it) and silently
    clamps to uniform sampling.  ``math.isfinite`` is the only test that names
    both, so it runs before the range checks, which keep their old messages for
    finite-but-out-of-range values.
    """
    try:
        finite = math.isfinite(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a finite number, got {value!r}") from None
    if not finite:
        raise ValueError(f"{name} must be finite, got {value!r}")


def _require_int(name: str, value: int) -> None:
    """Refuse a non-``int`` count before any comparison can pass it through.

    ``max_tokens=float("nan")`` slips ``< 1`` exactly like a NaN temperature, and
    a float ``top_k`` reaches the sampler as a truncated tensor value.  ``bool``
    is an ``int`` subclass, so it is rejected explicitly, as ``seed`` already is.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer, got {value!r}")


def check_seed_overflow(seed: int | None, n: int) -> None:
    """Reject ``seed + n - 1`` spilling past int64.

    ``SamplingParams`` does not know the candidate count (``n`` lives on the
    request), so the per-candidate split validates its last seed here, where
    both values are available, instead of silently wrapping in ``replace``.
    """
    if seed is None or n <= 1:
        return
    if seed + n - 1 > _MAX_SEED:
        raise ValueError(f"seed + n - 1 must be <= {_MAX_SEED}")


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
    seed: int | None = None
    ignore_eos: bool = False
    stop: list[str] | str | None = None
    stop_token_ids: list[int] = field(default_factory=list)
    skip_special_tokens: bool = True

    def __post_init__(self):
        # Non-finite first: the range checks below cannot see NaN (all their
        # comparisons are false) and let +inf through as "not too small".
        _require_finite("temperature", self.temperature)
        _require_finite("top_p", self.top_p)
        _require_finite("repetition_penalty", self.repetition_penalty)
        for name, value in (
            ("top_k", self.top_k),
            ("max_tokens", self.max_tokens),
            ("min_tokens", self.min_tokens),
        ):
            _require_int(name, value)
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
        if self.top_k > _MAX_TOP_K:
            raise ValueError(
                f"top_k must be <= {_MAX_TOP_K} (the per-row sampler tensor is int32), "
                f"got {self.top_k}"
            )
        if self.repetition_penalty <= 0:
            raise ValueError("repetition_penalty must be > 0")
        # `None` is the only "no seed" value: it keeps the historical
        # process-global RNG stream, so existing callers stay bit-identical.
        if self.seed is not None:
            if not isinstance(self.seed, int) or isinstance(self.seed, bool):
                raise ValueError("seed must be a non-negative integer")
            if self.seed < 0 or self.seed > _MAX_SEED:
                raise ValueError(f"seed must be in [0, {_MAX_SEED}]")
        if self.max_tokens < 1:
            raise ValueError("max_tokens must be >= 1")
        if self.min_tokens < 0 or self.min_tokens > self.max_tokens:
            raise ValueError("min_tokens must be in [0, max_tokens]")

        if isinstance(self.stop, str):
            self.stop = [self.stop]
        # A non-string entry is a *type* error, not an empty string: the truthiness
        # filter below keeps any truthy object, and the first thing that then fails
        # is ``len(s)`` in ``IncrementalDetokenizer.__init__`` (``utils/detokenizer.py``,
        # ``_holdback``).  That constructor runs in ``AsyncEngine._submit`` *outside*
        # the admission ``try`` and after ``add_request`` already produced a
        # Sequence, so the client's type mistake unwinds into ``_engine_loop`` and
        # latches ``self._fatal`` -- one bad ``stop`` entry kills the whole worker
        # thread instead of one 400.  Refusing it here keeps the failure where the
        # rest of the schema is checked: before a Sequence or a KV block exists.
        stop_entries = self.stop if self.stop is not None else []
        if not isinstance(stop_entries, (list, tuple)):
            # A bare scalar reaches the comprehension below and dies there with a
            # ``TypeError`` that says nothing about the field; name it instead.
            raise ValueError(
                f"stop must be a string or a list of strings, got "
                f"{type(stop_entries).__name__}"
            )
        for entry in stop_entries:
            if not isinstance(entry, str):
                raise ValueError(
                    f"stop entries must be strings, got {type(entry).__name__}"
                )
        # Empty stop strings would match immediately at position 0; drop them.
        self.stop = [s for s in (self.stop or []) if s]
        # ``stop_token_ids`` was *coerced*, not validated: ``int()`` rewrites
        # 1.9 -> 1, True -> 1 and "7" -> 7 without a word, so the id the caller
        # asked for is not the id ``Scheduler._finish_reason``'s
        # ``token_id in params.stop_token_ids`` compares against nor the one the
        # detokenizer withholds and trims.  The other failures are not even
        # ``ValueError``: ``[None]`` and ``[{"a": 1}]`` raise TypeError and
        # ``[float("inf")]`` raises OverflowError, so the documented
        # ``ValueError -> 400`` handler cannot name the field.  Validate with the
        # same doctrine the rest of the schema uses (``numbers.Integral``, as
        # ``Sequence.__init__`` does for prompt ids; ``bool`` refused as
        # ``_require_int`` does), then keep ``int()`` to normalise numpy ints.
        stop_id_entries = (
            self.stop_token_ids if self.stop_token_ids is not None else []
        )
        if not isinstance(stop_id_entries, (list, tuple)):
            raise ValueError(
                f"stop_token_ids must be a list of integers, got "
                f"{type(stop_id_entries).__name__}"
            )
        for entry in stop_id_entries:
            if isinstance(entry, bool) or not isinstance(entry, numbers.Integral):
                raise ValueError(
                    f"stop_token_ids entries must be integers, got {entry!r} "
                    f"({type(entry).__name__})"
                )
        self.stop_token_ids = [int(t) for t in stop_id_entries]
        # Bounded *after* the filter above: an all-blank list must still be free,
        # otherwise a request that stops on nothing would pay a 400.
        if len(self.stop) > _MAX_STOP_SEQUENCES:
            raise ValueError(
                f"stop must contain at most {_MAX_STOP_SEQUENCES} sequences, "
                f"got {len(self.stop)}"
            )
        if len(self.stop_token_ids) > _MAX_STOP_TOKEN_IDS:
            raise ValueError(
                f"stop_token_ids must contain at most {_MAX_STOP_TOKEN_IDS} ids, "
                f"got {len(self.stop_token_ids)}"
            )

    @property
    def greedy(self) -> bool:
        return self.temperature <= 1e-5

    @property
    def max_stop_len(self) -> int:
        return max((len(s) for s in self.stop), default=0)

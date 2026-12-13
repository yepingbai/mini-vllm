"""Request state: prompt + generated tokens + KV-cache block table."""

import numbers
from copy import copy
from enum import Enum, auto
from itertools import count
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from mini_vllm.sampling_params import SamplingParams


class SequenceStatus(Enum):
    WAITING = auto()
    RUNNING = auto()
    FINISHED = auto()


class Sequence:
    """One request as it moves through the scheduler.

    ``token_ids`` holds prompt tokens followed by generated tokens, so
    ``num_tokens`` is the sequence length the model sees. ``num_cached_tokens``
    counts tokens whose KV is already in the paged cache (it is one behind
    ``num_tokens`` while decoding, because the newest token's KV is computed by
    the next forward pass).
    """

    block_size: int = 256
    counter = count()

    def __init__(self, token_ids: list[int], sampling_params: "SamplingParams | None" = None):
        if not token_ids:
            raise ValueError("prompt must contain at least one token")
        # ``add_request``'s range guard is exact only for integers: a fractional
        # id is silently truncated by ``torch.tensor(..., dtype=torch.int64)``
        # (serving a prompt the caller never sent) and a NaN id passes every
        # comparison, then raises inside ``prepare_prefill`` -- after the
        # scheduler already charged its blocks, leaving the sequence stranded and
        # wedging every later ``generate()``.  Refuse it here, before any of that.
        #
        # ``bool`` is the one exception inside ``numbers.Integral``: it is a
        # subclass of ``int``, so ``True``/``False`` would pass the check below
        # and be embedded as 1/0 -- a prompt the caller never sent, by the same
        # mechanism this guard exists to prevent.  A prompt built from a
        # comparison (``[t > 0 for t in ids]``, ``numpy`` boolean masks) is the
        # realistic way to hit it.  ``SamplingParams`` refuses booleans for every
        # field it validates for the same reason, so refusing them here keeps one
        # request from accepting what its own parameters reject.
        for token in token_ids:
            if isinstance(token, bool) or not isinstance(token, numbers.Integral):
                raise ValueError(
                    f"prompt token id {token!r} ({type(token).__name__}) is not an integer"
                )
        from mini_vllm.sampling_params import SamplingParams

        self.seq_id: int = next(Sequence.counter)
        self.status = SequenceStatus.WAITING
        self.token_ids: list[int] = copy(token_ids)
        self.last_token: int = token_ids[-1]
        self.num_tokens: int = len(self.token_ids)
        self.num_prompt_tokens: int = len(token_ids)
        # The KV block geometry belongs to the engine that admitted this request,
        # not to the process.  ``set_block_size`` publishes to the class, so
        # resolving ``block_size`` through the class at every property access
        # lets a second engine (or a later reconfigure) silently re-decompose a
        # live sequence: ``num_blocks`` shrinks, ``block(i)`` returns a longer
        # prefix -- the exact token list fed to ``compute_hash`` -- and the tail
        # of its block table becomes unindexable.  Capture it once, here.
        self.block_size: int = Sequence.block_size
        self.num_cached_tokens: int = 0
        self.num_scheduled_tokens: int = 0
        self.is_prefill: bool = True
        self.block_table: list[int] = []
        self.sampling_params: SamplingParams = sampling_params or SamplingParams()
        self.finish_reason: str | None = None

    @classmethod
    def set_block_size(cls, block_size: int) -> None:
        cls.block_size = block_size

    def __len__(self) -> int:
        return self.num_tokens

    def __getitem__(self, key):
        return self.token_ids[key]

    @property
    def is_finished(self) -> bool:
        return self.status == SequenceStatus.FINISHED

    @property
    def num_completion_tokens(self) -> int:
        return self.num_tokens - self.num_prompt_tokens

    @property
    def prompt_token_ids(self) -> list[int]:
        return self.token_ids[: self.num_prompt_tokens]

    @property
    def completion_token_ids(self) -> list[int]:
        return self.token_ids[self.num_prompt_tokens :]

    @property
    def num_blocks(self) -> int:
        return (self.num_tokens + self.block_size - 1) // self.block_size

    @property
    def last_block_num_tokens(self) -> int:
        return self.num_tokens - (self.num_blocks - 1) * self.block_size

    def block(self, i: int) -> list[int]:
        assert 0 <= i < self.num_blocks
        return self.token_ids[i * self.block_size : (i + 1) * self.block_size]

    def append_token(self, token_id: int) -> None:
        self.token_ids.append(token_id)
        self.last_token = token_id
        self.num_tokens += 1

    # Tensor-parallel workers only need the scheduler-visible state, not the
    # whole prompt, so a compact pickle representation is used like nano-vllm.
    def __getstate__(self):
        last_state = self.last_token if not self.is_prefill else self.token_ids
        return (
            self.num_tokens,
            self.num_prompt_tokens,
            self.num_cached_tokens,
            self.num_scheduled_tokens,
            self.block_table,
            last_state,
            # Transported, not recomputed: ``__setstate__`` never runs
            # ``__init__``, and the class attribute is the *last* value any
            # engine published.  A worker that unpickled a bs=4 request after
            # another engine published bs=8 would otherwise re-decompose it
            # (num_blocks shrinks, ``block(i)`` -- the ``compute_hash`` input --
            # grows) and, because ``last_state`` is an int on the decode path,
            # lose ``is_prefill`` entirely and raise on the next pickle.
            self.block_size,
            self.is_prefill,
        )

    def __setstate__(self, state):
        if len(state) == 6:  # payload from before the geometry was transported
            (
                self.num_tokens,
                self.num_prompt_tokens,
                self.num_cached_tokens,
                self.num_scheduled_tokens,
                self.block_table,
                last_state,
            ) = state
            self.block_size = Sequence.block_size
            self.is_prefill = isinstance(last_state, list)
        else:
            (
                self.num_tokens,
                self.num_prompt_tokens,
                self.num_cached_tokens,
                self.num_scheduled_tokens,
                self.block_table,
                last_state,
                self.block_size,
                self.is_prefill,
            ) = state
        if isinstance(last_state, list):
            self.token_ids = last_state
            self.last_token = self.token_ids[-1]
        else:
            self.token_ids = []
            self.last_token = last_state

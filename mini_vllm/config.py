"""Engine configuration."""

import os
from dataclasses import dataclass
from typing import Any

import torch
from transformers import AutoConfig

from mini_vllm.platform import resolve_device

_STR_DTYPE_TO_TORCH = {
    "float16": torch.float16,
    "half": torch.float16,
    "bfloat16": torch.bfloat16,
    "float": torch.float32,
    "float32": torch.float32,
}

#: Dtypes the runtime can build a model in.  ``ModelRunner.__init__`` calls
#: ``torch.set_default_dtype(config.dtype)`` and that call -- not any check in
#: ``Config`` -- is currently what rejects an integer dtype, so the allow-list
#: here has to stay a subset of what it accepts.
_RUNTIME_DTYPES = (torch.float16, torch.bfloat16, torch.float32, torch.float64)


@dataclass(slots=True)
class Config:
    """Static engine configuration.

    Only ``model`` is required. ``num_kvcache_blocks`` is computed from the
    available memory when left at ``-1``.
    """

    model: str
    max_num_batched_tokens: int = 16384
    max_num_seqs: int = 512
    max_model_len: int | None = None
    gpu_memory_utilization: float = 0.9
    tensor_parallel_size: int = 1
    enforce_eager: bool = False
    device: str = "auto"
    dtype: Any = "auto"
    eos: int = -1
    kvcache_block_size: int = 256
    num_kvcache_blocks: int = -1
    enable_prefix_caching: bool = True
    seed: int = 0
    served_model_name: str | None = None
    hf_config: Any = None

    def __post_init__(self):
        if not os.path.isdir(self.model):
            raise ValueError(f"model must be a local directory, got: {self.model!r}")
        if self.kvcache_block_size < 1:
            raise ValueError("kvcache_block_size must be positive")
        if not 1 <= self.tensor_parallel_size <= 8:
            raise ValueError("tensor_parallel_size must be in [1, 8]")
        # The only field that never had a check, and the one that silently
        # reserves nonsense: model_runner multiplies the whole KV budget by it,
        # so 0 reserves nothing, a negative or NaN reserves garbage, and >1
        # promises memory that does not exist.  NaN fails this comparison too,
        # which is the point.  On CPU the value is ignored entirely (a fixed 0.5
        # budget is hardcoded), but a config that cannot run on GPU must still be
        # rejected at construction rather than at the first step.
        if not 0 < self.gpu_memory_utilization <= 1:
            raise ValueError(
                f"gpu_memory_utilization must be in (0, 1], got {self.gpu_memory_utilization!r}"
            )
        if self.max_num_batched_tokens < self.kvcache_block_size:
            # A single prefill chunk must be able to fill at least one block.
            self.max_num_batched_tokens = self.kvcache_block_size

        self.device = resolve_device(self.device)
        self.hf_config = AutoConfig.from_pretrained(self.model, trust_remote_code=True)

        max_positions = getattr(self.hf_config, "max_position_embeddings", 4096)
        if self.max_model_len is None:
            self.max_model_len = int(max_positions)
        else:
            self.max_model_len = min(int(self.max_model_len), int(max_positions))

        # A pool that cannot hold one full-length sequence can never serve a
        # request: the scheduler preempts its only sequence and then has nowhere
        # to put it.  Reject that up front instead of failing at the first step.
        # ``0`` means "size the pool from available memory", so it is exempt.
        if self.max_model_len < 1:
            raise ValueError(f"max_model_len must be positive, got {self.max_model_len}")
        if self.max_num_seqs < 1:
            # With no admission slot the scheduler can never place a sequence and
            # reports it as a KV shortage, which sends the user after the wrong knob.
            raise ValueError(f"max_num_seqs must be positive, got {self.max_num_seqs}")
        if self.num_kvcache_blocks < -1:
            # -1 means "size from available memory" and 0 means "size the pool
            # exactly from max_model_len"; anything below -1 is neither, and used
            # to reach the allocator as a negative count and fail there with a
            # shape error instead of naming the field.
            raise ValueError(
                f"num_kvcache_blocks must be -1 or >= 0, got {self.num_kvcache_blocks}"
            )
        min_blocks = (self.max_model_len + self.kvcache_block_size - 1) // self.kvcache_block_size
        if 0 < self.num_kvcache_blocks < min_blocks:
            raise ValueError(
                f"num_kvcache_blocks={self.num_kvcache_blocks} cannot hold a single sequence "
                f"of max_model_len={self.max_model_len} tokens at kvcache_block_size="
                f"{self.kvcache_block_size} (needs at least {min_blocks} blocks): raise "
                f"num_kvcache_blocks to >= {min_blocks} or lower max_model_len"
            )

        self.dtype = self._resolve_dtype()
        if self.served_model_name is None:
            self.served_model_name = os.path.basename(os.path.normpath(self.model))

    def _resolve_dtype(self) -> torch.dtype:
        """Resolve ``dtype``, then refuse anything the runtime cannot build in.

        Both sources go through the same check.  The string spellings were
        already validated (an unknown name raised here), but an explicit
        ``torch.dtype`` and a *checkpoint-declared* one were returned as-is, so
        ``dtype=torch.int8`` -- or a ``config.json`` saying ``"dtype": "int8"``
        with ``dtype="auto"`` -- reached ``ModelRunner.__init__`` and failed at
        ``torch.set_default_dtype`` with "only floating-point types are
        supported as the default type", which names neither the field nor the
        model.  ``float8`` needs the allow-list rather than an
        ``is_floating_point`` test: it is floating point, and still refused.
        """
        if isinstance(self.dtype, str) and self.dtype.lower() == "auto":
            dtype, source = self._checkpoint_dtype(), f"checkpoint {self.model!r}"
            # RELEASE_STANDARD 3.2/3.3: the default path is fp32 greedy and a
            # lower-precision path is enabled only by an *explicit* switch.  A
            # checkpoint that declares bfloat16/float16 would otherwise make the
            # shipped default -- ``--dtype auto`` -- build every weight in that
            # dtype without anyone asking, which is the one way a sub-fp32 path
            # can be entered silently.  An explicit ``dtype=...`` still reaches
            # the allow-list below untouched.
            if dtype in (torch.bfloat16, torch.float16):
                dtype = torch.float32
        elif isinstance(self.dtype, torch.dtype):
            dtype, source = self.dtype, "dtype"
        else:
            if self.dtype not in _STR_DTYPE_TO_TORCH:
                raise ValueError(f"unsupported dtype: {self.dtype!r}")
            dtype, source = _STR_DTYPE_TO_TORCH[self.dtype], "dtype"
        if dtype not in _RUNTIME_DTYPES:
            supported = ", ".join(str(candidate) for candidate in _RUNTIME_DTYPES)
            raise ValueError(
                f"unsupported dtype from {source}: {dtype} (mini-vllm can only run "
                f"{supported}; torch.set_default_dtype refuses integer and float8 "
                f"types, so accepting this would fail later in the model runner)"
            )
        return dtype

    def _checkpoint_dtype(self) -> torch.dtype:
        hf_dtype = getattr(self.hf_config, "dtype", None) or getattr(self.hf_config, "torch_dtype", None)
        if isinstance(hf_dtype, torch.dtype):
            return hf_dtype
        if isinstance(hf_dtype, str) and hf_dtype in _STR_DTYPE_TO_TORCH:
            return _STR_DTYPE_TO_TORCH[hf_dtype]
        # Checkpoints without explicit dtype metadata: float32 is the safe choice.
        return torch.float32

    # Convenient read-only aliases -------------------------------------------------
    @property
    def vocab_size(self) -> int:
        return int(self.hf_config.vocab_size)

    @property
    def num_hidden_layers(self) -> int:
        return int(self.hf_config.num_hidden_layers)


def token_id_upper_bound(vocab_size: int, tokenizer: object | None = None) -> int:
    """The exclusive upper bound on token ids that are addressable end to end.

    ``vocab_size`` is the embedding table's row count, i.e. the ids the model can
    *represent* as vectors.  It is not the ids it can *name*: Qwen3-0.6B ships a
    151936-row table while its tokenizer names 151669 tokens, so 267 ids in
    ``[151669, 151936)`` embed fine but ``convert_ids_to_tokens`` maps them to
    ``None`` and ``decode`` returns the empty string.  A token id arriving as a
    plain ``list[int]`` therefore passes every existing check (the HTTP schema
    only wants ``int``, the engine only asks whether the id fits the table), gets
    prefilled, and produces an empty completion with no error at all -- silent
    data loss for anyone streaming token ids.  Bounding the domain by the smaller
    of the two turns that into an ordinary refusal.

    A tokenizer that reports no usable length (or no tokenizer at all) leaves the
    table bound in force, which is the pre-existing behaviour.
    """
    limit = int(vocab_size)
    if tokenizer is not None:
        try:
            named = len(tokenizer)
        except TypeError:  # a tokenizer that is not sized cannot narrow anything
            named = 0
        if isinstance(named, int) and 0 < named < limit:
            limit = named
    return limit


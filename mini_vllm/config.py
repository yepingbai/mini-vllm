"""Engine configuration."""

import os
from dataclasses import dataclass
from typing import Any

import torch
from transformers import AutoConfig

from mini_vllm.platform import available_memory_bytes, resolve_device

_STR_DTYPE_TO_TORCH = {
    "float16": torch.float16,
    "half": torch.float16,
    "bfloat16": torch.bfloat16,
    "float": torch.float32,
    "float32": torch.float32,
}


def kv_block_bytes(
    hf_config: Any,
    *,
    block_size: int,
    dtype: torch.dtype,
    tensor_parallel_size: int = 1,
) -> int:
    """Bytes one paged KV block costs, matching the allocator's geometry.

    Single source of truth: ModelRunner delegates here so the bound in
    ``Config.__post_init__`` and the real allocation can never drift apart.
    """
    head_dim = getattr(hf_config, "head_dim", None) or (
        hf_config.hidden_size // hf_config.num_attention_heads
    )
    num_kv_heads = hf_config.num_key_value_heads // tensor_parallel_size
    return (
        2
        * hf_config.num_hidden_layers
        * block_size
        * num_kv_heads
        * head_dim
        * dtype.itemsize
    )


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
        # which is the point.  On CPU it caps the auto-size budget through
        # min(0.5, gpu_memory_utilization) (model_runner.py:241), so it is not
        # ignored there either, but a config that cannot run on GPU must still be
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

        # An explicit positive count reaches the allocator unclamped
        # (model_runner.py only sizes the pool when num_kvcache_blocks <= 0), so
        # a too-large value used to surface as a bare
        # "DefaultCPUAllocator: can't allocate memory" (or a CUDA OOM) that
        # names no config field instead of a usable error.  Bound it here, at
        # the only point where every input is already resolved.
        #
        # The budget is deliberately the same expression the CPU auto-sizer
        # uses (ModelRunner.allocate_kv_cache: 0.5 of available, or a tighter
        # gpu_memory_utilization), because this check runs in
        # Config.__post_init__ - BEFORE the weights are loaded
        # (llm_engine.py:37 -> model_runner.py:107).  available_memory_bytes()
        # therefore cannot see the 2.2 GiB of fp32 weights or the warmup
        # activations, and on a cgroup-v2 host whose memory.max is "max" it is
        # host-wide MemAvailable shared with every other process.  The number
        # below is an estimate, not an admission test, and the message says so.
        if self.num_kvcache_blocks > 0:
            block_bytes = kv_block_bytes(
                self.hf_config,
                block_size=self.kvcache_block_size,
                dtype=self.dtype,
                tensor_parallel_size=self.tensor_parallel_size,
            )
            available = available_memory_bytes(self.device)
            utilization = min(0.5, self.gpu_memory_utilization)
            budget = int(available * utilization)
            requested = self.num_kvcache_blocks * block_bytes
            if requested > budget:
                affordable = budget // block_bytes
                raise ValueError(
                    f"num_kvcache_blocks={self.num_kvcache_blocks} would need "
                    f"{requested / 2**30:.1f} GiB of KV cache, but this device is "
                    f"estimated to leave only {budget / 2**30:.1f} GiB for it "
                    f"({available / 2**30:.1f} GiB available x {utilization:.2f}). "
                    f"The estimate is taken before the model weights and "
                    f"activations are loaded, so the real limit is lower: use "
                    f"num_kvcache_blocks <= {affordable}, or -1 to size the pool "
                    f"from available memory"
                )

        if self.served_model_name is None:
            self.served_model_name = os.path.basename(os.path.normpath(self.model))

    def _resolve_dtype(self) -> torch.dtype:
        if not isinstance(self.dtype, str) or self.dtype.lower() != "auto":
            if isinstance(self.dtype, torch.dtype):
                return self.dtype
            if self.dtype in _STR_DTYPE_TO_TORCH:
                return _STR_DTYPE_TO_TORCH[self.dtype]
            raise ValueError(f"unsupported dtype: {self.dtype!r}")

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

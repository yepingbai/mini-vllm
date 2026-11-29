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

        self.dtype = self._resolve_dtype()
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

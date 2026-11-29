"""Vocabulary-parallel embedding and LM head."""

import torch
import torch.distributed as dist
import torch.nn.functional as F
from torch import nn

from mini_vllm.utils.context import get_context
from mini_vllm.utils.parallel import get_tp_rank, get_tp_size


class VocabParallelEmbedding(nn.Module):
    def __init__(self, num_embeddings: int, embedding_dim: int):
        super().__init__()
        self.tp_rank = get_tp_rank()
        self.tp_size = get_tp_size()
        assert num_embeddings % self.tp_size == 0
        self.num_embeddings = num_embeddings
        self.num_embeddings_per_partition = num_embeddings // self.tp_size
        self.vocab_start_idx = self.num_embeddings_per_partition * self.tp_rank
        self.vocab_end_idx = self.vocab_start_idx + self.num_embeddings_per_partition
        # Store the table as [dim, vocab] and expose the [vocab, dim] view: the
        # shape, the loaders and the tied-weight path are unchanged, but
        # ``weight.t()`` is contiguous, so the LM-head GEMM runs with a
        # non-transposed B instead of paying BLAS's B-packing on every step
        # (fp32 CPU, 8 threads: 1.5x at M=1, 1.3x at M=8).
        storage = torch.empty(embedding_dim, self.num_embeddings_per_partition)
        self.weight = nn.Parameter(storage.t())
        self.weight.weight_loader = self.weight_loader

    def weight_loader(self, param: nn.Parameter, loaded_weight: torch.Tensor) -> None:
        shard_size = param.data.size(0)
        start_idx = self.tp_rank * shard_size
        param.data.copy_(loaded_weight.narrow(0, start_idx, shard_size))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if self.tp_size > 1:
            mask = (x >= self.vocab_start_idx) & (x < self.vocab_end_idx)
            x = mask * (x - self.vocab_start_idx)
        y = F.embedding(x, self.weight)
        if self.tp_size > 1:
            y = mask.unsqueeze(1) * y
            dist.all_reduce(y)
        return y


class ParallelLMHead(VocabParallelEmbedding):
    def __init__(self, num_embeddings: int, embedding_dim: int, bias: bool = False):
        assert not bias, "LM head bias is not supported"
        super().__init__(num_embeddings, embedding_dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        context = get_context()
        if context.is_prefill:
            # Only the last token of each prefill sequence needs logits.
            last_indices = context.cu_seqlens_q[1:] - 1
            x = x[last_indices].contiguous()
        # ``weight`` is a [vocab, dim] view over [dim, vocab] storage, so
        # ``weight.t()`` is contiguous and ``mm`` can stream it without the
        # transposed-B packing that ``F.linear`` performs every step.
        if x.dim() == 2:
            logits = torch.mm(x, self.weight.t())
        else:  # pragma: no cover - callers always pass 2-D hidden states
            logits = F.linear(x, self.weight)
        if self.tp_size > 1:
            all_logits = [torch.empty_like(logits) for _ in range(self.tp_size)] if self.tp_rank == 0 else None
            dist.gather(logits, all_logits, 0)
            logits = torch.cat(all_logits, -1) if self.tp_rank == 0 else None
        return logits

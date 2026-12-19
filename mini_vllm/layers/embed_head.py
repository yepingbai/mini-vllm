"""Vocabulary-parallel embedding and LM head."""

import torch
import torch.distributed as dist
import torch.nn.functional as F
from torch import nn

from mini_vllm.layers.linear import _linear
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
        self.weight = nn.Parameter(torch.empty(self.num_embeddings_per_partition, embedding_dim))
        self.weight.weight_loader = self.weight_loader

    def weight_loader(self, param: nn.Parameter, loaded_weight: torch.Tensor) -> None:
        shard_size = param.data.size(0)
        # Every rank loads the FULL vocabulary table and narrows its own shard
        # out of it, so the source must hold exactly ``num_embeddings`` rows.
        # ``narrow`` truncates rather than complain, which used to make a
        # checkpoint with more rows than the config declares load "successfully"
        # with its tail dropped (token ids past the declared vocabulary became
        # unaddressable), and a shorter one fail later inside narrow with a
        # shape message that names neither the vocabulary nor the config.
        expected_rows = shard_size * self.tp_size
        rows = loaded_weight.size(0) if loaded_weight.dim() > 0 else 0
        if rows != expected_rows:
            raise ValueError(
                f"embedding table mismatch: the checkpoint has {rows} rows but the model "
                f"declares num_embeddings={expected_rows}"
                + (f" (per-partition {shard_size}, tp={self.tp_size})" if self.tp_size > 1 else "")
                + "; the vocabulary must agree exactly, because slicing a longer table would "
                "silently drop token ids and a shorter one cannot fill the table"
            )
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
        # Shares the decode fast path (batch-1 pad + column panels) with the
        # attention/MLP GEMMs instead of carrying its own copy of the padding.
        logits = _linear(x, self.weight)
        if self.tp_size > 1:
            all_logits = [torch.empty_like(logits) for _ in range(self.tp_size)] if self.tp_rank == 0 else None
            dist.gather(logits, all_logits, 0)
            logits = torch.cat(all_logits, -1) if self.tp_rank == 0 else None
        return logits

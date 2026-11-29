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
        self.weight = nn.Parameter(torch.empty(self.num_embeddings_per_partition, embedding_dim))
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


#: Target size of one vocabulary tile of the LM-head weight (bytes).  The tied
#: 151936x1024 fp32 head is 622 MB and is read once per decode step; a single
#: ``F.linear`` makes BLAS pack that whole B operand on every call, so one DRAM
#: weight pass turns into pack-write + pack-read + weight-read.  Tiling the
#: vocabulary keeps each tile and its pack buffer resident in L3: on the fixed
#: workload the head GEMM drops 57 -> 35 ms at M=8 and 27 -> 19 ms at M=2,
#: while every logit is still one K=hidden fp32 dot product against the same
#: row (verified bitwise identical to the untiled call for M in 1, 2, 8, 512).
_LM_HEAD_TILE_BYTES = 16 << 20


class ParallelLMHead(VocabParallelEmbedding):
    def __init__(self, num_embeddings: int, embedding_dim: int, bias: bool = False):
        assert not bias, "LM head bias is not supported"
        super().__init__(num_embeddings, embedding_dim)

    def _linear(self, x: torch.Tensor) -> torch.Tensor:
        """``x @ weight.T`` over tiles of the (per-rank) vocabulary dimension."""
        weight = self.weight
        rows = weight.size(0)
        tile = max(1, _LM_HEAD_TILE_BYTES // (weight.size(1) * weight.element_size()))
        if tile >= rows:
            return F.linear(x, weight)
        tiles = [F.linear(x, weight[start : start + tile]) for start in range(0, rows, tile)]
        return torch.cat(tiles, dim=-1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        context = get_context()
        if context.is_prefill:
            # Only the last token of each prefill sequence needs logits.
            last_indices = context.cu_seqlens_q[1:] - 1
            x = x[last_indices].contiguous()
        logits = self._linear(x)
        if self.tp_size > 1:
            all_logits = [torch.empty_like(logits) for _ in range(self.tp_size)] if self.tp_rank == 0 else None
            dist.gather(logits, all_logits, 0)
            logits = torch.cat(all_logits, -1) if self.tp_rank == 0 else None
        return logits

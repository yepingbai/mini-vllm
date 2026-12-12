"""Linear layers with tensor-parallel sharding (nano-vllm structure)."""

import torch
import torch.distributed as dist
import torch.nn.functional as F
from torch import nn

from mini_vllm.utils.parallel import get_tp_rank, get_tp_size


def divide(numerator: int, denominator: int) -> int:
    assert numerator % denominator == 0, f"{numerator} not divisible by {denominator}"
    return numerator // denominator


def _require_full_shard(loaded_weight: torch.Tensor, tp_dim: int, full_size: int, what: str) -> None:
    """Refuse a checkpoint shard whose source axis is not the full unsharded axis.

    ``Tensor.narrow`` clamps an out-of-range *start* and only raises when the
    window runs off the end, so a source tensor that is **too long** on the
    sharded axis is silently truncated to its first ``shard_size`` entries: the
    load succeeds and the model keeps weights from the wrong slice.  The too
    short direction already raises, so only the upper bound is checked here.
    """
    actual = loaded_weight.size(tp_dim)
    if actual != full_size:
        raise ValueError(
            f"{what}: checkpoint tensor has extent {actual} on axis {tp_dim}, but the "
            f"full unsharded axis is {full_size}; refusing to narrow a mismatched shard "
            f"(a longer source would be silently truncated, a shorter one already raises)"
        )


# Column panels used by the decode ``torch.bmm`` path.  Splitting the output
# features into panels turns one small-M GEMM into C independent GEMMs that ride
# the batch dimension of ``bmm``, so the intra-op pool parallelises them even
# when M is 2 (batch-1 decode) or 8 (small-batch decode).  See ``_linear``.
_BMM_PANELS = 8

# Very large weights (the 622 MB ``[151936, 1024]`` LM head) want *fewer*, wider
# panels: 8 panels of 78 MB reach only ~34 GB/s, 4 panels of 155 MB reach ~52
# GB/s at 8 threads (M=2 18.2 -> 12.0 ms, M=8 27.7 -> 16.7 ms).  Only the panel
# count changes, so each logit is still the same K-ordered dot product.
# The threshold is in *elements*: a row count here is unreachable (the head has
# 151,936 rows), which is exactly how the first attempt became a silent no-op.
_LARGE_WEIGHT_ELEMS = 64_000_000
_BMM_PANELS_LARGE = 4


def _panel_plan(weight: torch.Tensor, bias: torch.Tensor | None):
    """Step-invariant decode-panel decision for one weight: (n_panels, panels, out_features)."""
    if (
        bias is not None
        or weight.dim() != 2
        or not weight.is_contiguous()
        or weight.size(0) % _BMM_PANELS != 0
    ):
        return None
    n_panels = (
        _BMM_PANELS_LARGE
        if weight.numel() >= _LARGE_WEIGHT_ELEMS and weight.size(0) % _BMM_PANELS_LARGE == 0
        else _BMM_PANELS
    )
    panels = weight.size(0) // n_panels
    return n_panels, weight.view(n_panels, panels, weight.size(1)).transpose(1, 2), weight.size(0)


def _linear(
    x: torch.Tensor,
    weight: torch.Tensor,
    bias: torch.Tensor | None = None,
    cache: dict | None = None,
) -> torch.Tensor:
    """``F.linear`` tuned for the small-M decode shapes on CPU.

    Two decode-only tweaks, both value-preserving for the rows that are kept:

    1. Column panels: the weight is read as ``[C, out/C, in].transpose(1, 2)``,
       a pure view with no copy and no extra memory, and the panels are batched
       into ``torch.bmm``.  Each panel is an independent GEMM, so the pool has C
       work items instead of one small-M call.  Measured on the 622 MB
       ``[151936, 1024]`` head at 8 threads: M=1 34.8 ms (plain GEMV) -> 18.9 ms,
       M=8 40.4 ms -> 29.0 ms.
    2. Batch-1 padding, *only* when the panel branch does not apply: an
       ``[1, in]`` activation hits the serial GEMV path, which barely uses the
       intra-op thread pool, so a duplicated second row pushes BLAS onto the
       multi-threaded GEMM kernel (1024x4096: 0.80 ms -> 0.25 ms at 8 threads).
       That measurement predates the panels and does not survive them: with the
       parallelism already provided by the panel dimension, the extra row only
       doubles the FLOPs.  Measured at 8 threads, M=1 panel bmm vs M=2 padded:
       gate_up ``[6144, 1024]`` 0.443 ms/57 GB/s vs 0.616 ms/41 GB/s, down
       ``[1024, 3072]`` 0.241/52 vs 0.335/38, o_proj ``[1024, 2048]``
       0.133/63 vs 0.175/48, head ``[151936, 1024]`` 15.85/39 vs 17.75/35
       (qkv ``[4096, 1024]`` is a wash).  ~10.5 ms of a 94.3 ms batch-1 step.

    ``M > _BMM_PANELS`` (prefill), non-2D inputs and biased weights fall through
    to plain ``F.linear`` unchanged.
    """
    if x.dim() == 2 and 0 < x.size(0) <= _BMM_PANELS:
        rows = x.size(0)
        # The panel decision and the [C, out/C, in] view depend only on the
        # weight, so they are computed once instead of once per step per layer.
        # ``data_ptr`` guards the identity of the storage (weight_loader loads
        # with copy_, which keeps it; a rebind such as the tied LM head changes
        # it and re-plans).
        if cache is None:
            plan = _panel_plan(weight, bias)
        else:
            key = (weight.data_ptr(), bias is None)
            entry = cache.get(key)
            if entry is None:
                entry = cache[key] = (weight, _panel_plan(weight, bias))
            plan = entry[1]
        if plan is not None:
            n_panels, weight_panels, out_features = plan
            out = torch.bmm(x.expand(n_panels, -1, -1), weight_panels)
            # [C, rows, panels] -> [rows, C * panels]; panel c holds output
            # columns c*panels .. (c+1)*panels - 1, so this keeps column order.
            out = out.transpose(0, 1).reshape(rows, out_features)
            return out[:rows]
        if rows == 1:
            padded = x.expand(2, -1)
            if not padded.is_contiguous():
                padded = padded.contiguous()
            return F.linear(padded, weight, bias)[:rows]
        return F.linear(x, weight, bias)
    return F.linear(x, weight, bias)


class LinearBase(nn.Module):
    def __init__(
        self,
        input_size: int,
        output_size: int,
        bias: bool = False,
        tp_dim: int | None = None,
    ):
        super().__init__()
        self.tp_dim = tp_dim
        # Per-module plan cache for the decode panel path (see _linear).
        self._linear_cache = {}
        self.tp_rank = get_tp_rank()
        self.tp_size = get_tp_size()
        self.weight = nn.Parameter(torch.empty(output_size, input_size))
        self.weight.weight_loader = self.weight_loader
        if bias:
            self.bias = nn.Parameter(torch.empty(output_size))
            self.bias.weight_loader = self.weight_loader
        else:
            self.register_parameter("bias", None)

    def weight_loader(self, param: nn.Parameter, loaded_weight: torch.Tensor) -> None:  # pragma: no cover
        raise NotImplementedError

    def forward(self, x: torch.Tensor) -> torch.Tensor:  # pragma: no cover
        raise NotImplementedError


class ReplicatedLinear(LinearBase):
    def __init__(self, input_size: int, output_size: int, bias: bool = False):
        super().__init__(input_size, output_size, bias)

    def weight_loader(self, param: nn.Parameter, loaded_weight: torch.Tensor) -> None:
        param.data.copy_(loaded_weight)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return _linear(x, self.weight, self.bias, self._linear_cache)


class ColumnParallelLinear(LinearBase):
    def __init__(self, input_size: int, output_size: int, bias: bool = False):
        super().__init__(input_size, divide(output_size, get_tp_size()), bias, 0)

    def weight_loader(self, param: nn.Parameter, loaded_weight: torch.Tensor) -> None:
        param_data = param.data
        shard_size = param_data.size(self.tp_dim)
        _require_full_shard(
            loaded_weight, self.tp_dim, shard_size * self.tp_size,
            f"ColumnParallelLinear(tp_rank={self.tp_rank}/{self.tp_size})",
        )
        start_idx = self.tp_rank * shard_size
        loaded_weight = loaded_weight.narrow(self.tp_dim, start_idx, shard_size)
        param_data.copy_(loaded_weight)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return _linear(x, self.weight, self.bias, self._linear_cache)


class MergedColumnParallelLinear(ColumnParallelLinear):
    """Column-parallel layer merging several output blocks (e.g. gate + up)."""

    def __init__(self, input_size: int, output_sizes: list[int], bias: bool = False):
        self.output_sizes = output_sizes
        super().__init__(input_size, sum(output_sizes), bias)

    def weight_loader(self, param: nn.Parameter, loaded_weight: torch.Tensor, loaded_shard_id: int) -> None:
        param_data = param.data
        shard_offset = sum(self.output_sizes[:loaded_shard_id]) // self.tp_size
        shard_size = self.output_sizes[loaded_shard_id] // self.tp_size
        param_data = param_data.narrow(self.tp_dim, shard_offset, shard_size)
        loaded_weight = loaded_weight.chunk(self.tp_size, self.tp_dim)[self.tp_rank]
        param_data.copy_(loaded_weight)


class QKVParallelLinear(ColumnParallelLinear):
    """Fused Q/K/V projection; the KV heads may be fewer than the Q heads."""

    def __init__(
        self,
        hidden_size: int,
        head_size: int,
        total_num_heads: int,
        total_num_kv_heads: int | None = None,
        bias: bool = False,
    ):
        tp_size = get_tp_size()
        total_num_kv_heads = total_num_kv_heads or total_num_heads
        self.head_size = head_size
        self.num_heads = divide(total_num_heads, tp_size)
        self.num_kv_heads = divide(total_num_kv_heads, tp_size)
        output_size = (total_num_heads + 2 * total_num_kv_heads) * self.head_size
        super().__init__(hidden_size, output_size, bias)

    def weight_loader(self, param: nn.Parameter, loaded_weight: torch.Tensor, loaded_shard_id: str) -> None:
        param_data = param.data
        assert loaded_shard_id in ("q", "k", "v")
        if loaded_shard_id == "q":
            shard_size = self.num_heads * self.head_size
            shard_offset = 0
        elif loaded_shard_id == "k":
            shard_size = self.num_kv_heads * self.head_size
            shard_offset = self.num_heads * self.head_size
        else:
            shard_size = self.num_kv_heads * self.head_size
            shard_offset = self.num_heads * self.head_size + self.num_kv_heads * self.head_size
        param_data = param_data.narrow(self.tp_dim, shard_offset, shard_size)
        loaded_weight = loaded_weight.chunk(self.tp_size, self.tp_dim)[self.tp_rank]
        param_data.copy_(loaded_weight)


class RowParallelLinear(LinearBase):
    def __init__(self, input_size: int, output_size: int, bias: bool = False):
        super().__init__(divide(input_size, get_tp_size()), output_size, bias, 1)

    def weight_loader(self, param: nn.Parameter, loaded_weight: torch.Tensor) -> None:
        param_data = param.data
        if param_data.ndim == 1:  # bias is replicated
            param_data.copy_(loaded_weight)
            return
        shard_size = param_data.size(self.tp_dim)
        _require_full_shard(
            loaded_weight, self.tp_dim, shard_size * self.tp_size,
            f"RowParallelLinear(tp_rank={self.tp_rank}/{self.tp_size})",
        )
        start_idx = self.tp_rank * shard_size
        loaded_weight = loaded_weight.narrow(self.tp_dim, start_idx, shard_size)
        param_data.copy_(loaded_weight)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        y = _linear(x, self.weight, self.bias if self.tp_rank == 0 else None, self._linear_cache)
        if self.tp_size > 1:
            dist.all_reduce(y)
        return y

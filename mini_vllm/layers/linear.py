"""Linear layers with tensor-parallel sharding (nano-vllm structure)."""

import torch
import torch.distributed as dist
import torch.nn.functional as F
from torch import nn

from mini_vllm.utils.parallel import get_tp_rank, get_tp_size


def divide(numerator: int, denominator: int) -> int:
    assert numerator % denominator == 0, f"{numerator} not divisible by {denominator}"
    return numerator // denominator


# Column panels used by the decode ``torch.bmm`` path.  Splitting the output
# features into panels turns one small-M GEMM into C independent GEMMs that ride
# the batch dimension of ``bmm``, so the intra-op pool parallelises them even
# when M is 2 (batch-1 decode) or 8 (small-batch decode).  See ``_linear``.
_BMM_PANELS = 8

# Very large weights (the 622 MB ``[151936, 1024]`` LM head) get their own bmm
# *orientation*: the weight is handed to BLAS as the row-contiguous A operand
# (``[C, panels, in]``) and the activation as the ``[C, in, rows]`` B operand,
# instead of the other way round.  Measured at 8 threads on ``[151936, 1024]``
# (min of 5, every variant matching ``F.linear`` to 1e-3): the transposed-B form
# streams the head at 33 GB/s (M=8 18.9 ms) and 57 GB/s (M=1 11.0 ms), while the
# weight-as-A form reaches 42 GB/s (14.8 ms) and 68 GB/s (9.1 ms); it also makes
# the panel count flat, so the default 8 panels is used for the head too.
# Only the operand order changes, so each logit is still the same K-ordered dot
# product.  The threshold is in *elements*: a row count here is unreachable (the
# head has 151,936 rows), which is exactly how the first attempt became a silent
# no-op.  Smaller weights keep the transposed-B form, which measured faster for
# them (qkv/down/o_proj at M=1: 0.68-0.71x in the A-contiguous form).
_LARGE_WEIGHT_ELEMS = 64_000_000
# Panel count of the large-weight branch, in the weight-as-A orientation.  It is
# the same 8 as the default because that orientation is panel-count flat on the
# head (C=8/16/32 = 14.8/14.9/14.1 ms at M=8, versus 30.4/30.1/28.5 ms for the
# transposed-B form, which is why the old 4-panel exception existed).
_BMM_PANELS_LARGE = 8


def _linear(x: torch.Tensor, weight: torch.Tensor, bias: torch.Tensor | None = None) -> torch.Tensor:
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
        use_panels = (
            bias is None
            and weight.dim() == 2
            and weight.is_contiguous()
            and weight.size(0) % _BMM_PANELS == 0
        )
        padded = x
        if rows == 1 and not use_panels:
            padded = x.expand(2, -1)
            if not padded.is_contiguous():
                padded = padded.contiguous()
        if use_panels:
            if weight.numel() >= _LARGE_WEIGHT_ELEMS and weight.size(0) % _BMM_PANELS == 0:
                # Large-weight (LM head) branch: weight-as-A orientation.  Only
                # this branch changes; every other shape keeps the transposed-B
                # form below, which measured faster for them.
                n_panels = _BMM_PANELS_LARGE
                panels = weight.size(0) // n_panels
                # [C, panels, in] is row-contiguous, so BLAS reads it as A.
                weight_panels = weight.view(n_panels, panels, weight.size(1))
                out = torch.bmm(weight_panels, padded.expand(n_panels, -1, -1).transpose(1, 2))
                # [C, panels, rows] -> [rows, C * panels]; panel c holds output
                # columns c*panels .. (c+1)*panels - 1, so this keeps column order.
                out = out.permute(2, 0, 1).reshape(padded.size(0), weight.size(0))
                return out[:rows]
            n_panels = _BMM_PANELS
            panels = weight.size(0) // n_panels
            weight_panels = weight.view(n_panels, panels, weight.size(1)).transpose(1, 2)
            out = torch.bmm(padded.expand(n_panels, -1, -1), weight_panels)
            # [C, rows, panels] -> [rows, C * panels]; panel c holds output
            # columns c*panels .. (c+1)*panels - 1, so this keeps column order.
            out = out.transpose(0, 1).reshape(padded.size(0), weight.size(0))
            return out[:rows]
        return F.linear(padded, weight, bias)[:rows]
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
        return _linear(x, self.weight, self.bias)


class ColumnParallelLinear(LinearBase):
    def __init__(self, input_size: int, output_size: int, bias: bool = False):
        super().__init__(input_size, divide(output_size, get_tp_size()), bias, 0)

    def weight_loader(self, param: nn.Parameter, loaded_weight: torch.Tensor) -> None:
        param_data = param.data
        shard_size = param_data.size(self.tp_dim)
        start_idx = self.tp_rank * shard_size
        loaded_weight = loaded_weight.narrow(self.tp_dim, start_idx, shard_size)
        param_data.copy_(loaded_weight)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return _linear(x, self.weight, self.bias)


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
        start_idx = self.tp_rank * shard_size
        loaded_weight = loaded_weight.narrow(self.tp_dim, start_idx, shard_size)
        param_data.copy_(loaded_weight)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        y = _linear(x, self.weight, self.bias if self.tp_rank == 0 else None)
        if self.tp_size > 1:
            dist.all_reduce(y)
        return y

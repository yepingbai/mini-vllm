"""Minimal tensor-parallel state.

nano-vllm reads the rank from ``torch.distributed``. Doing the same here would
force every CPU run to initialize a process group, so the rank/size are kept in
module level state that :class:`~mini_vllm.engine.model_runner.ModelRunner`
sets before building the model. ``torch.distributed`` is only touched when
``world_size > 1``.
"""

_TP_RANK = 0
_TP_SIZE = 1


def init_parallel_state(rank: int, size: int) -> None:
    global _TP_RANK, _TP_SIZE
    _TP_RANK = int(rank)
    _TP_SIZE = int(size)


def get_tp_rank() -> int:
    return _TP_RANK


def get_tp_size() -> int:
    return _TP_SIZE

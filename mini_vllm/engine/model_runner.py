"""Owns the model and the paged KV cache, and turns a batch of sequences into
sampled tokens. This is the only place that talks to the device."""

import os
import pickle
import torch
import torch.distributed as dist
from multiprocessing.synchronize import Event
from multiprocessing.shared_memory import SharedMemory

from mini_vllm.config import Config, token_id_upper_bound
from mini_vllm.engine.sequence import Sequence
from mini_vllm.layers.sampler import Sampler
from mini_vllm.models import get_model_class
from mini_vllm.platform import (
    attention_backend,
    available_memory_bytes,
    is_cuda,
    prefill_threads,
)
from mini_vllm.utils.context import get_context, reset_context, set_context
from mini_vllm.utils.loader import load_model
from mini_vllm.utils.parallel import init_parallel_state


#: Below this many new tokens in a single sequence a widened prefill pool is not
#: worth the decode penalty it leaves behind; the width sweep behind the number
#: is documented on ``ModelRunner.wide_prefill_applies``.
_WIDE_PREFILL_MIN_TOKENS = 256

#: Mask that keeps a derived seed inside torch's accepted non-negative int64
#: range (``SamplingParams`` rejects negatives; ``-1`` is the "unseeded" marker).
_SEED_MASK = (1 << 63) - 1


def mix_seed_with_step(seed: int, step: int) -> int:
    """Advance a seeded row's generator seed by one decode step.

    ``Sampler._seeded_multinomial`` builds a fresh ``torch.Generator`` for every
    draw and calls ``manual_seed(seed)``.  Handing it the request seed unchanged
    restarts that stream at the *same* state on every step, so a seeded row
    repeats the same draw for as long as its row of probabilities is stable --
    a ``temperature > 0`` request degenerates into a fixed token instead of
    sampling.  Mixing the completion-token index into the seed keeps each draw a
    pure function of ``(seed, step, that row's probs)`` -- reproducible, still
    independent of what else shares the batch -- while making successive steps
    independent.  Step 0 keeps the request seed, so the first token of a seeded
    request is unchanged, and the map is a bijection in ``seed`` for a fixed
    step, so distinct request seeds (``_candidate_params`` uses ``seed + j``)
    stay distinct.
    """
    if step == 0:
        return seed
    return (seed * 6364136223846793005 + step * 1442695040888963407) & _SEED_MASK


class ModelRunner:
    #: Default token window of the dense decode mirror, and its memory budget.
    #: 160 tokens covers a 128-token prompt plus 32 greedy steps, i.e. the whole
    #: decode phase of the short-context workloads where the gather overhead is
    #: a measurable share of the step.
    MIRROR_MAX_LEN_DEFAULT = 160
    MIRROR_BUDGET_MB_DEFAULT = 300

    def __init__(
        self,
        config: Config,
        rank: int = 0,
        event: Event | list[Event] | None = None,
        tokenizer: object | None = None,
    ):
        self.config = config
        # The ids this runner may *sample* are bounded by what the tokenizer can
        # name, not by the lm_head width: Qwen3-0.6B's table has 151936 rows but
        # only 151669 tokens are addressable, and an id in the tail embeds fine
        # and decodes to ``''``.  ``add_request`` already refuses such prompt and
        # stop ids with the same bound; sampling is the one path that could still
        # produce one, so the bound is threaded to the sampler below.  No
        # tokenizer (a spawned TP worker, a unit test) keeps the table bound.
        self.vocab_size = token_id_upper_bound(config.vocab_size, tokenizer)
        self.hf_config = config.hf_config
        self.block_size = config.kvcache_block_size
        # A spawned TP worker imports mini_vllm fresh, so the class attribute is
        # still the module default (256) even though this runner uses
        # ``config.kvcache_block_size``. Publish it before warmup builds any
        # Sequence, otherwise Sequence geometry and prepare_decode's slot math
        # disagree with the KV pool and writes land in another block's slots.
        Sequence.set_block_size(self.block_size)
        self.device = config.device
        self.enforce_eager = config.enforce_eager or not is_cuda(self.device)
        self.world_size = config.tensor_parallel_size
        self.rank = rank
        self.event = event

        if self.world_size > 1:
            if not is_cuda(self.device):
                raise NotImplementedError("tensor parallelism requires a CUDA device")
            dist.init_process_group(
                "nccl", "tcp://localhost:2333", world_size=self.world_size, rank=rank
            )
            torch.cuda.set_device(rank)
        init_parallel_state(rank, self.world_size)

        # Bounded dense decode mirror (allocated with the KV cache below).
        # ``None`` disables it: every decode step then takes the paged gather.
        self.kv_mirror = None
        self.mirror_stride = 0
        self.mirror_seqs = 0
        self._mirror_plan = None
        self._mirror_row_of: dict[int, int] = {}
        self._mirror_row_seq: list[Sequence | None] = []
        self._mirror_filled: list[int] = []
        self._mirror_last_use: list[int] = []
        self._mirror_step = 0

        self.backend = attention_backend(self.device)
        if self.backend == "flash" and self.block_size % 256 != 0:
            raise ValueError("the flash-attn paged backend requires kvcache_block_size % 256 == 0")

        default_dtype = torch.get_default_dtype()
        try:
            default_device = torch.get_default_device()
        except AttributeError:  # pragma: no cover - very old torch
            default_device = "cpu"

        torch.set_default_dtype(config.dtype)
        torch.set_default_device(self.device)
        try:
            model_cls = get_model_class(self.hf_config)
            self.model = model_cls(self.hf_config, backend=self.backend)
            load_model(self.model, config.model)
            self.model.eval()
            self.sampler = Sampler()
            self.warmup_model()
            self.allocate_kv_cache()
            if not self.enforce_eager:
                self.capture_cudagraph()
        finally:
            # ``torch.set_default_device(device)`` *installs* a ``torch.utils._device``
            # DeviceContext TorchFunctionMode, so every later Python call into the torch
            # API pays an extra dispatch; only ``set_default_device(None)`` pops it again.
            # Restoring with a literal "cpu" left that mode on the process for the whole
            # run (measurable on every decode step), so uninstall it when the real default
            # device was the CPU and only re-install the mode for a non-CPU device.
            if str(default_device).startswith("cpu"):
                torch.set_default_device(None)
            else:
                torch.set_default_device(default_device)
            torch.set_default_dtype(default_dtype)

        self._default_device = default_device

        if self.world_size > 1:
            if rank == 0:
                self.shm = SharedMemory(name="minivllm", create=True, size=2**20)
                dist.barrier()
            else:
                dist.barrier()
                self.shm = SharedMemory(name="minivllm")
                self.loop()

    # ------------------------------------------------------------ TP plumbing
    def exit(self) -> None:
        if self.world_size > 1:
            self.shm.close()
            dist.barrier()
            if self.rank == 0:
                self.shm.unlink()
        if not self.enforce_eager:
            del self.graphs, self.graph_pool
        if is_cuda(self.device):
            torch.cuda.synchronize()
        if dist.is_available() and dist.is_initialized():
            dist.destroy_process_group()

    def loop(self) -> None:
        while True:
            method_name, args = self.read_shm()
            self.call(method_name, *args)
            if method_name == "exit":
                break

    def read_shm(self):
        assert self.world_size > 1 and self.rank > 0
        self.event.wait()
        n = int.from_bytes(self.shm.buf[0:4], "little")
        method_name, *args = pickle.loads(self.shm.buf[4 : n + 4])
        self.event.clear()
        return method_name, args

    def write_shm(self, method_name, *args) -> None:
        assert self.world_size > 1 and self.rank == 0
        data = pickle.dumps([method_name, *args])
        n = len(data)
        self.shm.buf[0:4] = n.to_bytes(4, "little")
        self.shm.buf[4 : n + 4] = data
        for event in self.event:
            event.set()

    def call(self, method_name, *args):
        if self.world_size > 1 and self.rank == 0:
            self.write_shm(method_name, *args)
        return getattr(self, method_name)(*args)

    # --------------------------------------------------------------- lifecycle
    def warmup_model(self) -> None:
        if is_cuda(self.device):
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats()
            seq_len = min(self.config.max_num_batched_tokens, self.config.max_model_len)
            num_seqs = max(1, min(self.config.max_num_batched_tokens // seq_len, self.config.max_num_seqs))
        else:
            # Keep the CPU warmup short: it only needs to trigger lazy init.
            seq_len = min(self.config.max_model_len, 64, self.config.max_num_batched_tokens)
            num_seqs = 1
        seqs = [Sequence([0] * seq_len) for _ in range(num_seqs)]
        for seq in seqs:
            seq.num_scheduled_tokens = seq_len
        self.run(seqs, True)
        if is_cuda(self.device):
            torch.cuda.empty_cache()

    def _kv_block_bytes(self) -> int:
        hf_config = self.hf_config
        num_kv_heads = hf_config.num_key_value_heads // self.world_size
        head_dim = getattr(hf_config, "head_dim", None) or (
            hf_config.hidden_size // hf_config.num_attention_heads
        )
        return (
            2
            * hf_config.num_hidden_layers
            * self.block_size
            * num_kv_heads
            * head_dim
            * self.config.dtype.itemsize
        )

    def allocate_kv_cache(self) -> None:
        config = self.config
        hf_config = self.hf_config
        num_kv_heads = hf_config.num_key_value_heads // self.world_size
        head_dim = getattr(hf_config, "head_dim", None) or (
            hf_config.hidden_size // hf_config.num_attention_heads
        )
        block_bytes = self._kv_block_bytes()

        if config.num_kvcache_blocks <= 0:
            if is_cuda(self.device):
                free, total = torch.cuda.mem_get_info()
                used = total - free
                peak = torch.cuda.memory_stats()["allocated_bytes.all.peak"]
                current = torch.cuda.memory_stats()["allocated_bytes.all.current"]
                config.num_kvcache_blocks = int(
                    total * config.gpu_memory_utilization - used - peak + current
                ) // block_bytes
            else:
                # CPU: size the cache for the worst case batch, bounded by RAM
                # and by the same utilization knob the CUDA path honours.  The
                # 0.5 cap keeps the shipped default (0.9) bit-for-bit identical
                # to the previous behaviour; util below 0.5 shrinks the budget.
                # Invariant: num_kvcache_blocks * block_bytes <= util * available.
                worst_case = (
                    (config.max_model_len + self.block_size - 1) // self.block_size
                ) * config.max_num_seqs
                # Invariant: the *sum* of everything this method and
                # allocate_kv_mirror() reserve stays inside util * available.
                # The mirror is a sibling heap allocation of up to
                # MIRROR_BUDGET_MB_DEFAULT (300) MiB that used to be handed out
                # on top of this budget, so a tight MemoryMax scope could be
                # sized past its limit and OOM-killed instead of failing fast.
                budget = int(available_memory_bytes() * min(0.5, config.gpu_memory_utilization))
                budget = max(0, budget - self._kv_mirror_plan(num_kv_heads, head_dim)[2])
                config.num_kvcache_blocks = min(worst_case, budget // block_bytes)
        if config.num_kvcache_blocks <= 0:
            raise RuntimeError(
                "not enough memory for a single KV-cache block; "
                "lower max_model_len/max_num_seqs or gpu_memory_utilization"
            )
        # Same contract as Config.__post_init__, re-checked after auto-sizing:
        # a pool that cannot hold one full-length sequence is not usable.  Do not
        # clamp upwards -- that would silently exceed the memory budget.
        min_blocks = (config.max_model_len + self.block_size - 1) // self.block_size
        if config.num_kvcache_blocks < min_blocks:
            raise RuntimeError(
                "not enough memory for the KV cache: "
                f"{config.num_kvcache_blocks} blocks x {self.block_size} tokens cannot hold a "
                f"single sequence of max_model_len={config.max_model_len} tokens "
                f"(needs at least {min_blocks} blocks): raise gpu_memory_utilization, lower "
                f"max_model_len, or pass num_kvcache_blocks >= {min_blocks}"
            )

        self.kv_cache = torch.empty(
            2,
            hf_config.num_hidden_layers,
            config.num_kvcache_blocks,
            self.block_size,
            num_kv_heads,
            head_dim,
            dtype=config.dtype,
            device=self.device,
        )
        layer_id = 0
        for module in self.model.modules():
            if hasattr(module, "k_cache") and hasattr(module, "v_cache"):
                module.k_cache = self.kv_cache[0, layer_id]
                module.v_cache = self.kv_cache[1, layer_id]
                layer_id += 1
        self.allocate_kv_mirror(num_kv_heads, head_dim)

    # ------------------------------------------------------- dense KV mirror
    def _kv_mirror_plan(self, num_kv_heads: int, head_dim: int) -> tuple[int, int, int]:
        """``(stride, rows, bytes)`` the dense mirror will allocate, or ``(0, 0, 0)``.

        Kept as a pure function so the KV-cache sizer can charge the mirror to
        the same memory budget *before* it divides by ``block_bytes``; the two
        allocations are siblings on the heap and only the paged pool used to be
        charged.
        """
        if not getattr(self, "enforce_eager", False):
            # A captured CUDA graph would freeze ``mirror_index`` at capture time
            # and replay a stale read, so the mirror is eager-decode only.
            return 0, 0, 0
        budget_mb = int(os.environ.get("MINI_VLLM_KV_MIRROR_MB", self.MIRROR_BUDGET_MB_DEFAULT))
        if budget_mb <= 0:
            return 0, 0, 0
        stride = int(os.environ.get("MINI_VLLM_KV_MIRROR_MAXLEN", "0")) or self.MIRROR_MAX_LEN_DEFAULT
        stride = max(1, min(stride, self.config.max_model_len))
        per_token = (
            2
            * self.hf_config.num_hidden_layers
            * num_kv_heads
            * head_dim
            * self.config.dtype.itemsize
        )
        rows = min(self.config.max_num_seqs, (budget_mb * 2**20) // (stride * per_token))
        if rows < 2:
            return 0, 0, 0
        # The tensor is (2, layers, rows, stride, kv_heads, head_dim) and
        # ``per_token`` already carries the 2 * layers * kv_heads * head_dim
        # factor, so one row costs exactly ``stride * per_token`` bytes.
        return stride, rows, rows * stride * per_token

    def allocate_kv_mirror(self, num_kv_heads: int, head_dim: int) -> None:
        """Allocate the bounded dense mirror and hand per-layer views to attention.

        Bytes are ``2 (K,V) * num_hidden_layers * rows * stride * num_kv_heads *
        head_dim * dtype.itemsize``; ``rows`` is whatever fits the budget at the
        requested window, so the mirror can never grow with ``max_model_len``.
        """
        stride, rows, _ = self._kv_mirror_plan(num_kv_heads, head_dim)
        if rows < 2:
            return
        self.mirror_stride, self.mirror_seqs = stride, rows
        self.kv_mirror = torch.empty(
            2,
            self.hf_config.num_hidden_layers,
            rows,
            stride,
            num_kv_heads,
            head_dim,
            dtype=self.config.dtype,
            device=self.device,
        )
        layer_id = 0
        for module in self.model.modules():
            if hasattr(module, "k_mirror") and hasattr(module, "v_mirror"):
                module.k_mirror = self.kv_mirror[0, layer_id]
                module.v_mirror = self.kv_mirror[1, layer_id]
                layer_id += 1
        self._mirror_row_seq = [None] * rows
        self._mirror_filled = [0] * rows
        self._mirror_last_use = [0] * rows

    def _take_mirror_row(
        self,
        current: dict[int, Sequence],
        row_of: dict[int, int],
        row_seq: list[Sequence | None],
        filled: list[int],
        last_use: list[int],
    ) -> int | None:
        """Return a free row, else evict the least recently used absent row.

        A sequence can leave the scheduler without ever being marked finished
        (abort, or a client that disconnects), so completion alone cannot be
        trusted to recycle rows.  Evicting a row whose sequence is not in this
        step's batch keeps the mirror from degrading to a permanent gather after
        a few aborts; the evicted row is rebuilt from the paged cache before it
        is read again.
        """
        for row, seq in enumerate(row_seq):
            if seq is None:
                return row
        candidates = [row for row, seq in enumerate(row_seq) if seq.seq_id not in current]
        if not candidates:
            return None
        row = min(candidates, key=lambda r: last_use[r])
        evicted = row_seq[row]
        if evicted is not None:
            row_of.pop(evicted.seq_id, None)
        row_seq[row] = None
        filled[row] = 0
        return row

    def _release_finished_mirror_rows(self) -> None:
        """Give a finished sequence's row back, so the next admission reuses it."""
        for seq_id, row in list(self._mirror_row_of.items()):
            seq = self._mirror_row_seq[row]
            if seq is not None and seq.is_finished:
                del self._mirror_row_of[seq_id]
                self._mirror_row_seq[row] = None
                self._mirror_filled[row] = 0

    def _can_rebuild_mirror_row(self, seq: Sequence, start: int) -> bool:
        """Whether ``_rebuild_mirror_row`` can copy ``[0, start)`` without raising.

        The rebuild is a plain copy of the slots ``_gather_cached`` reads, so
        this predicate has to mirror that gather's consumption exactly: the
        first ``ceil(start / block_size)`` table entries, the negative entries
        skipped, and the surviving ids used to index the paged cache.  Every way
        the gather can fail has to be refused *here*, because the rebuild pass
        runs after the rows are chosen and writes as it goes -- a raise there
        would leave earlier rows holding foreign KV with no bookkeeping to say
        so.  Being byte-equivalent also rules out over-refusal: a row this
        accepts is one the gather would have accepted, and a row it refuses
        degrades to the paged gather, which is correct on its own.
        """
        if start <= 0:
            return True
        table = seq.block_table
        if not table:
            return False
        k_cache = self.kv_cache[0, 0]
        block_size = k_cache.size(1)
        num_blocks = (start + block_size - 1) // block_size
        ids = [b for b in table[:num_blocks] if b >= 0]
        if not ids or max(ids) >= k_cache.size(0):
            return False
        return len(ids) * block_size >= start

    def _rebuild_mirror_row(self, seq: Sequence, row: int, start: int) -> bool:
        """Copy ``[0, start)`` of ``seq`` out of the paged cache into ``row``.

        Needed only when a row is (re)assigned to a sequence that already has
        cached tokens: prefix-cache hits, chunked prefill resumed in a new row,
        or a preempted sequence that is recomputed partially.  It is a plain
        copy of the same slots the gather would read, so it cannot change values.
        """
        if start <= 0:
            return True
        if not seq.block_table:
            return False
        from mini_vllm.layers.attention import _gather_cached

        for layer_id in range(self.kv_cache.size(1)):
            k_i, v_i = _gather_cached(
                self.kv_cache[0, layer_id], self.kv_cache[1, layer_id], seq.block_table, start
            )
            self.kv_mirror[0, layer_id, row, :start] = k_i
            self.kv_mirror[1, layer_id, row, :start] = v_i
        return True

    def plan_kv_mirror(self, seqs: list[Sequence], is_prefill: bool) -> None:
        """Decide which rows this step writes, or give up and use the gather.

        Success leaves every planned row holding exactly the KV of positions
        ``[0, end)`` of its sequence *after* ``store_kvcache`` runs, which is the
        invariant that makes ``mirror_index is not None`` both "written this
        step" and "safe to read this step".  Failure (a context longer than the
        window, more sequences than rows, or a row that cannot be rebuilt) leaves
        ``mirror_index`` unset: no mirror write, no mirror read, plain gather.
        """
        self._mirror_plan = None
        if self.kv_mirror is None:
            return
        self._release_finished_mirror_rows()
        if len(seqs) > self.mirror_seqs:
            return
        if not is_prefill and len(seqs) < 2:
            # Batch-1 decode already reads the paged cache zero-copy through
            # ``_cache_view``; a mirror row could not speed that up, so do not
            # charge the step a write it can never repay.  The row is rebuilt
            # from the paged cache if this sequence later joins a batch.
            return
        if not is_prefill and len({len(seq) for seq in seqs}) > 1:
            # Mixed-length decode: the dense read is masked by ``context_lens``,
            # but a row shorter than the longest leaves positions past its own
            # length holding another generation's tokens, and the batched SDPA
            # does not exclude them reliably on this backend (cycle 130141:
            # three prompts of length 16/6/18 decoded to [15,0,0,0] vs the
            # reference [15,21,80,44], with the paged gather exact).  The mirror
            # is only a bandwidth win when every row reads the same length, so
            # ragged batches take the paged gather.
            return
        step = self._mirror_step + 1
        stride = self.mirror_stride
        plan: dict[int, tuple[int, int, int]] = {}
        # Every field this plan mutates is staged in a local shadow and committed
        # only after the last sequence succeeds (reserve-then-commit).  The three
        # bail-outs below therefore leave the runner exactly as it was found: a
        # half-built plan used to keep the bindings and last-use stamps of the
        # sequences already walked, discard their ``filled`` values, and advance
        # ``_mirror_step`` with no rollback, which is an inconsistent mirror row
        # whenever the step falls back to the paged gather.
        filled = list(self._mirror_filled)
        row_of = dict(self._mirror_row_of)
        row_seq = list(self._mirror_row_seq)
        last_use = list(self._mirror_last_use)
        current = {seq.seq_id: seq for seq in seqs}
        pending: list[tuple[Sequence, int, int, int]] = []
        for seq in seqs:
            if is_prefill:
                start = seq.num_cached_tokens
                end = start + seq.num_scheduled_tokens
            else:
                start = len(seq) - 1
                end = len(seq)
            if end > stride:
                return
            row = row_of.get(seq.seq_id)
            if row is None:
                row = self._take_mirror_row(current, row_of, row_seq, filled, last_use)
                if row is None:
                    return
                row_of[seq.seq_id] = row
                row_seq[row] = seq
                filled[row] = 0
            if filled[row] != start and not self._can_rebuild_mirror_row(seq, start):
                # Refuse *every* case the rebuild could raise on, not just the
                # empty table: the rebuild pass below writes as it goes, so a
                # raise there would leave earlier rows physically overwritten
                # while the committed plan still bound them to their previous
                # owners (and ``filled[row] == start`` would then suppress those
                # owners' next mandatory rebuild, feeding SDPA a stranger's KV).
                # ``_can_rebuild_mirror_row`` mirrors the gather's consumption
                # exactly, so this bail also keeps the pass below infallible.
                return
            pending.append((seq, row, start, end))
        # Every sequence is accepted; only now is it safe to touch the tensors.
        rebuilt: list[int] = []
        for seq, row, start, end in pending:
            if filled[row] != start:
                if not self._rebuild_mirror_row(seq, row, start):
                    # Unreachable while the predicate above mirrors the gather.
                    # If a future gather gains a refusal mode, the rows written
                    # by this pass hold another sequence's KV, so unbind them
                    # from their committed owners instead of leaving a stale
                    # ``filled[row] == start`` that would suppress the rebuild
                    # they need.
                    for done_row in rebuilt:
                        owner = self._mirror_row_seq[done_row]
                        if owner is not None:
                            self._mirror_row_of.pop(owner.seq_id, None)
                        self._mirror_row_seq[done_row] = None
                        self._mirror_filled[done_row] = 0
                    return
                rebuilt.append(row)
            filled[row] = end
            last_use[row] = step
            plan[seq.seq_id] = (row, start, end)
        self._mirror_step = step
        self._mirror_filled = filled
        self._mirror_row_of = row_of
        self._mirror_row_seq = row_seq
        self._mirror_last_use = last_use
        self._mirror_plan = plan

    # ------------------------------------------------------------- input prep
    def _to_device(self, values, dtype):
        tensor = torch.tensor(
            values,
            dtype=dtype,
            pin_memory=is_cuda(self.device) and torch.cuda.is_available(),
        )
        return tensor.to(self.device, non_blocking=True)

    def prepare_block_tables(self, seqs: list[Sequence]) -> torch.Tensor:
        max_len = max(len(seq.block_table) for seq in seqs)
        block_tables = [seq.block_table + [-1] * (max_len - len(seq.block_table)) for seq in seqs]
        return self._to_device(block_tables, torch.int32)

    def prepare_prefill(self, seqs: list[Sequence]):
        input_ids, positions = [], []
        cu_seqlens_q, cu_seqlens_k = [0], [0]
        max_seqlen_q = max_seqlen_k = 0
        slot_mapping = []
        mirror_index = []
        plan = self._mirror_plan
        for seq in seqs:
            start = seq.num_cached_tokens
            seqlen_q = seq.num_scheduled_tokens
            end = start + seqlen_q
            seqlen_k = end
            input_ids.extend(seq[start:end])
            positions.extend(range(start, end))
            cu_seqlens_q.append(cu_seqlens_q[-1] + seqlen_q)
            cu_seqlens_k.append(cu_seqlens_k[-1] + seqlen_k)
            max_seqlen_q = max(seqlen_q, max_seqlen_q)
            max_seqlen_k = max(seqlen_k, max_seqlen_k)
            if not seq.block_table:  # warmup: no cache allocated yet
                continue
            if plan is not None:
                row = plan[seq.seq_id][0]
                mirror_index.extend(
                    range(row * self.mirror_stride + start, row * self.mirror_stride + end)
                )
            start_block = start // self.block_size
            end_block = (end + self.block_size - 1) // self.block_size
            for i in range(start_block, end_block):
                slot_start = seq.block_table[i] * self.block_size
                if i == start_block:
                    slot_start += start % self.block_size
                if i != end_block - 1:
                    slot_end = seq.block_table[i] * self.block_size + self.block_size
                else:
                    slot_end = seq.block_table[i] * self.block_size + end - i * self.block_size
                slot_mapping.extend(range(slot_start, slot_end))

        block_tables = None
        if cu_seqlens_k[-1] > cu_seqlens_q[-1]:  # cached prefix / chunked prefill
            block_tables = self.prepare_block_tables(seqs)
        input_ids = self._to_device(input_ids, torch.int64)
        positions = self._to_device(positions, torch.int64)
        cu_seqlens_q = self._to_device(cu_seqlens_q, torch.int32)
        cu_seqlens_k = self._to_device(cu_seqlens_k, torch.int32)
        slot_mapping = self._to_device(slot_mapping, torch.int32)
        mirror_index = self._to_device(mirror_index, torch.int32) if plan is not None else None
        set_context(
            True,
            cu_seqlens_q,
            cu_seqlens_k,
            max_seqlen_q,
            max_seqlen_k,
            slot_mapping,
            None,
            block_tables,
            mirror_index=mirror_index,
        )
        return input_ids, positions

    def prepare_decode(self, seqs: list[Sequence]):
        input_ids, positions, slot_mapping, context_lens = [], [], [], []
        mirror_index = []
        mirror_rows = []
        plan = self._mirror_plan
        for seq in seqs:
            input_ids.append(seq.last_token)
            positions.append(len(seq) - 1)
            context_lens.append(len(seq))
            slot_mapping.append(seq.block_table[-1] * self.block_size + seq.last_block_num_tokens - 1)
            if plan is not None:
                row = plan[seq.seq_id][0]
                mirror_index.append(row * self.mirror_stride + len(seq) - 1)
                mirror_rows.append(row)
        input_ids = self._to_device(input_ids, torch.int64)
        positions = self._to_device(positions, torch.int64)
        slot_mapping = self._to_device(slot_mapping, torch.int32)
        context_lens = self._to_device(context_lens, torch.int32)
        block_tables = self.prepare_block_tables(seqs)
        mirror_index = self._to_device(mirror_index, torch.int32) if plan is not None else None
        mirror_rows = self._mirror_rows_arg(mirror_rows) if plan is not None else None
        set_context(
            False,
            slot_mapping=slot_mapping,
            context_lens=context_lens,
            block_tables=block_tables,
            mirror_index=mirror_index,
            mirror_rows=mirror_rows,
        )
        return input_ids, positions

    def _mirror_rows_arg(self, rows: list[int]) -> torch.Tensor | None:
        """Return the batch-order row list, or ``None`` when it is the identity.

        Rows are owned per sequence, so a row released mid-batch leaves a hole
        and ``rows != 0..batch-1``.  Decoding then has to gather those rows
        instead of slicing the first ``batch`` of them, which would read another
        sequence's K/V (or a released row) for every entry after the hole.
        """
        if rows == list(range(len(rows))):
            return None
        return self._to_device(rows, torch.long)

    def prepare_sample(self, seqs: list[Sequence]):
        params = [seq.sampling_params for seq in seqs]
        temperatures = self._to_device([p.temperature for p in params], torch.float32)
        top_ks = self._to_device([p.top_k if not p.greedy else -1 for p in params], torch.int32)
        top_ps = self._to_device([p.top_p if not p.greedy else 1.0 for p in params], torch.float32)
        penalty_values = [p.repetition_penalty for p in params]
        penalties = self._to_device(penalty_values, torch.float32)

        # Flatten each sequence's tokens and record its span, so the sampler can
        # gather the tokens that a repetition penalty applies to.
        token_ids: torch.Tensor | None = None
        cu_seqlens: torch.Tensor | None = None
        # `penalty != 1` matters in both directions: <1 boosts seen tokens, so the
        # history must be gathered whenever any row deviates from 1.0 either way.
        if any(abs(value - 1.0) > 1e-5 for value in penalty_values):
            flat: list[int] = []
            offsets = [0]
            for seq in seqs:
                flat.extend(seq.token_ids)
                offsets.append(len(flat))
            if flat:
                token_ids = self._to_device(flat, torch.int64)
                cu_seqlens = self._to_device(offsets, torch.int64)
        return temperatures, top_ks, top_ps, penalties, token_ids, cu_seqlens

    def prepare_seeds(self, seqs: list[Sequence]):
        """Per-row int64 seeds, or ``None`` when no row asked for one.

        ``-1`` marks an unseeded row (draw from the global stream).  Returning
        ``None`` for a wholly unseeded batch means no allocation and no sampler
        branch change for existing callers.
        """
        values = []
        for seq in seqs:
            seed = seq.sampling_params.seed
            if seed is None:
                values.append(-1)
            else:
                values.append(mix_seed_with_step(seed, seq.num_completion_tokens))
        if all(value < 0 for value in values):
            return None
        return self._to_device(values, torch.int64)

    def prepare_bans(self, seqs: list[Sequence]):
        """Ids a row must not draw yet, as flat ``(row, id)`` pairs.

        ``min_tokens`` says the first ``min_tokens`` completion tokens may not be
        eos/stop.  ``Scheduler._finish_reason`` compares ``num_completion_tokens``
        AFTER the token was appended, so its window is ``n + 1 < min_tokens``; the
        same predicate is applied here, before the draw, which is what actually
        keeps the token out of the completion.  Returns ``(None, None)`` -- no
        allocation, no tensor op -- whenever no row is inside its window.
        """
        eos, vocab_size = self.config.eos, self.config.vocab_size
        rows: list[int] = []
        ids: list[int] = []
        for row, seq in enumerate(seqs):
            params = seq.sampling_params
            if seq.num_completion_tokens + 1 >= params.min_tokens:
                continue  # outside the window: eos/stop stay legal
            banned = set(params.stop_token_ids)
            if not params.ignore_eos:
                banned.add(eos)
            # A -1 eos sentinel or an out-of-range stop id would silently ban the
            # wrong row entries under negative indexing, so filter, never clamp.
            banned = {token_id for token_id in banned if 0 <= token_id < vocab_size}
            if not banned or len(banned) >= vocab_size:
                continue  # degenerate row: an all -inf logits row must never happen
            for token_id in banned:
                rows.append(row)
                ids.append(token_id)
        if not ids:
            return None, None
        return self._to_device(ids, torch.int64), self._to_device(rows, torch.int64)

    # --------------------------------------------------------------- execution
    @staticmethod
    def wide_prefill_applies(positions: torch.Tensor) -> bool:
        """True when a prefill is one long sequence, the only shape that widens.

        Widening the intra-op pool past one thread per physical core is plain
        SMT oversubscription, and measuring the width sweep (16 / 20 / 24) showed
        the price is a *step*, not a slope: decode_b8 paid 0.9747 at 20 threads
        and 0.9709 at 24 while prefill gained 1.1307 and 1.2324.  The cost
        therefore does not shrink when the pool is narrowed, it is what a widened
        prefill leaves behind for the decode steps that follow it, so the only
        place the wide pool is worth having is a prefill long enough to dominate
        the run -- a single long prompt.

        "One sequence" is read from the geometry ``prepare_prefill`` emits: it
        concatenates ``range(start, end)`` per sequence, so a single sequence is
        the only case whose flattened positions are strictly +1 throughout.  A
        batch of short prompts restarts the range at every sequence boundary and
        is excluded, which keeps decode_b8 (8 x 128) and decode_b1 (1 x 128) on
        the baseline path exactly -- by this predicate and by the length floor.
        """
        if positions.numel() < _WIDE_PREFILL_MIN_TOKENS:
            return False
        return bool((positions[1:] - positions[:-1] == 1).all())

    @torch.inference_mode()
    def run_model(self, input_ids: torch.Tensor, positions: torch.Tensor, is_prefill: bool) -> torch.Tensor:
        if is_prefill or self.enforce_eager or input_ids.size(0) > 512:
            if not is_prefill:
                return self.model.compute_logits(self.model(input_ids, positions))
            return self._run_prefill(input_ids, positions)
        bs = input_ids.size(0)
        context = get_context()
        graph = self.graphs[next(x for x in self.graph_bs if x >= bs)]
        graph_vars = self.graph_vars
        graph_vars["input_ids"][:bs] = input_ids
        graph_vars["positions"][:bs] = positions
        graph_vars["slot_mapping"].fill_(-1)
        graph_vars["slot_mapping"][:bs] = context.slot_mapping
        graph_vars["context_lens"].zero_()
        graph_vars["context_lens"][:bs] = context.context_lens
        graph_vars["block_tables"][:bs, : context.block_tables.size(1)] = context.block_tables
        graph.replay()
        return self.model.compute_logits(graph_vars["outputs"][:bs])

    def _run_prefill(self, input_ids: torch.Tensor, positions: torch.Tensor) -> torch.Tensor:
        """Prefill forward at the wider prefill thread count, restored afterwards.

        The intra-op pool is process-global and is created once at startup with
        the ``--threads`` count, which is the right number for decode (b1 is
        best at 8 and degrades by ~14% at 12) but starves prefill, a
        compute-bound GEMM phase that keeps scaling to one thread per physical
        core (ttft 1323.6 -> 852.4 ms, 1.55x, on the gate host).  Widening only
        around the prefill forward keeps the configured count meaning the decode
        count, so ``--threads`` keeps its meaning and no gate flag changes.

        The restore lives in ``finally``: a decode step that inherited the wide
        pool would lose ~14%, so leaking the count on an exception is the exact
        failure this guards.  ``torch.get_num_threads()`` is read rather than
        cached because it is the process-wide state the engine itself was
        configured with, and a caller may have changed it.
        """
        # Two counts, not one: a prefill that opts into the SMT width, and the
        # 16-thread count every prefill else keeps.  Falling back to the decode
        # count here would slow every batched prefill by ~20% to first token.
        target = prefill_threads(wide=self.wide_prefill_applies(positions))
        configured = torch.get_num_threads()
        if target <= configured:
            return self.model.compute_logits(self.model(input_ids, positions))
        torch.set_num_threads(target)
        try:
            return self.model.compute_logits(self.model(input_ids, positions))
        finally:
            torch.set_num_threads(configured)

    def check_block_size_agrees(self) -> None:
        """Refuse to step if another engine republished the process-global block size.

        ``Sequence.block_size`` is class state, while the slot arithmetic in
        ``prepare_decode`` uses *this* runner's ``self.block_size``.  A second
        engine with a different ``kvcache_block_size`` silently republishes the
        global (``LLMEngine.__init__``), after which this runner's decode slots
        address another block's slots: generation keeps producing plausible but
        wrong tokens instead of failing.  One integer comparison per step turns
        that into a loud error naming both values.
        """
        if Sequence.block_size != self.block_size:
            raise RuntimeError(
                f"Sequence.block_size is {Sequence.block_size} but this runner was built for "
                f"kvcache_block_size {self.block_size}: a second engine in this process "
                "republished the process-global block size, so KV slots no longer address "
                "this runner's cache"
            )

    def run(self, seqs: list[Sequence], is_prefill: bool) -> list[int]:
        self.check_block_size_agrees()
        self.plan_kv_mirror(seqs, is_prefill)
        input_ids, positions = self.prepare_prefill(seqs) if is_prefill else self.prepare_decode(seqs)
        if self.rank == 0:
            temperatures, top_ks, top_ps, penalties, history, cu_seqlens = self.prepare_sample(seqs)
            seeds = self.prepare_seeds(seqs)
            ban_ids, ban_rows = self.prepare_bans(seqs)
            logits = self.run_model(input_ids, positions, is_prefill)
            token_ids = self.sampler(
                logits,
                temperatures,
                top_ks,
                top_ps,
                repetition_penalties=penalties,
                token_ids=history,
                cu_seqlens=cu_seqlens,
                ban_ids=ban_ids,
                ban_rows=ban_rows,
                seeds=seeds,
                vocab_size=self.vocab_size,
            ).tolist()
        else:
            self.run_model(input_ids, positions, is_prefill)
            token_ids = None
        reset_context()
        return token_ids

    @torch.inference_mode()
    def capture_cudagraph(self) -> None:
        config = self.config
        hf_config = self.hf_config
        max_bs = min(self.config.max_num_seqs, 512)
        max_num_blocks = (config.max_model_len + self.block_size - 1) // self.block_size
        input_ids = torch.zeros(max_bs, dtype=torch.int64)
        positions = torch.zeros(max_bs, dtype=torch.int64)
        slot_mapping = torch.zeros(max_bs, dtype=torch.int32)
        context_lens = torch.zeros(max_bs, dtype=torch.int32)
        block_tables = torch.zeros(max_bs, max_num_blocks, dtype=torch.int32)
        outputs = torch.zeros(max_bs, hf_config.hidden_size)

        candidates = [1, 2, 4, 8] + list(range(16, max_bs + 1, 16))
        self.graph_bs = sorted({bs for bs in candidates if bs <= max_bs})
        self.graphs = {}
        self.graph_pool = None

        for bs in reversed(self.graph_bs):
            graph = torch.cuda.CUDAGraph()
            set_context(
                False,
                slot_mapping=slot_mapping[:bs],
                context_lens=context_lens[:bs],
                block_tables=block_tables[:bs],
            )
            outputs[:bs] = self.model(input_ids[:bs], positions[:bs])  # warmup
            with torch.cuda.graph(graph, self.graph_pool):
                outputs[:bs] = self.model(input_ids[:bs], positions[:bs])  # capture
            if self.graph_pool is None:
                self.graph_pool = graph.pool()
            self.graphs[bs] = graph
            torch.cuda.synchronize()
            reset_context()

        self.graph_vars = dict(
            input_ids=input_ids,
            positions=positions,
            slot_mapping=slot_mapping,
            context_lens=context_lens,
            block_tables=block_tables,
            outputs=outputs,
        )

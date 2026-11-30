"""Pin the KV-mirror *budget* arithmetic at the exact b8 gate boundary.

Why this file exists
--------------------
``ModelRunner.allocate_kv_mirror`` sizes the dense decode mirror with

    per_token = 2 * num_hidden_layers * num_kv_heads * head_dim * itemsize
    rows      = min(max_num_seqs, budget_bytes // (stride * per_token))

(model_runner.py:266-273, ``stride`` = 160, ``budget`` = 300 MiB by default,
model_runner.py:26-27).  ``plan_kv_mirror`` then refuses the *whole* batch when
``len(seqs) > self.mirror_seqs`` (model_runner.py:370-371) -- there is no
partial mirror.  So rows is a cliff, not a dial: one row short of the batch
size does not degrade to a smaller mirror, it deletes the mirror for that
batch entirely, with no allocation error and no test failing.

The timing gate's decode_b8 case is exactly 8 sequences of 128 prompt tokens
plus 16 greedy tokens (benchmarks/golden/golden.json:perf_cases.decode_b8,
benchmarks/bench_gate.py:237,239-242) -> max extent 144 <= stride 160, and
max_num_seqs=16 (bench_gate.py:224) does not bind.  Hence the b8 case needs
8 rows, i.e. >= 280.0 MiB, and the shipped 300 MiB leaves only 20 MiB (0.57
row) of headroom.  These tests pin both sides of that boundary and the
wholesale bail, using a fake ``torch.empty`` (technique reused from
tests/test_kv_mirror_alloc.py) so nothing is allocated and no GPU/weights are
needed -- the shipped arithmetic runs unmodified.

Geometry (gate model, /data/home/lucasbai/models/Qwen3-0.6B/config.json):
    28 layers, 8 KV heads, head_dim 128, fp32 (bench_gate.py:222 dtype="float32")
    per_token = 2 * 28 * 8 * 128 * 4 = 229_376 B
    one 160-token row = 36_700_160 B = 35.0 MiB exactly
    280 MiB = 293_601_280 B = 8 * 36_700_160 B exactly -> rows 8
    279 MiB = 292_552_704 B = 8 rows - 1 MiB           -> rows 7
"""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch

from mini_vllm.engine.model_runner import ModelRunner

MIB = 2**20

# --- gate geometry, pinned ------------------------------------------------
# Source: the gate's model dir (benchmarks/results/env.json "model" block and
# /data/home/lucasbai/models/Qwen3-0.6B/config.json): num_hidden_layers 28,
# num_key_value_heads 8, hidden_size 1024, num_attention_heads 16, head_dim 128.
# dtype: benchmarks/bench_gate.py:222 passes dtype="float32".
LAYERS = 28
KV_HEADS = 8
HEAD_DIM = 128
HIDDEN_SIZE = 1024
ATTN_HEADS = 16
DTYPE = torch.float32

# --- model_runner.py constants this file is about -------------------------
ROW_TOKENS = 160  # ModelRunner.MIRROR_MAX_LEN_DEFAULT (model_runner.py:26)
SHIPPED_BUDGET_MB = 300  # ModelRunner.MIRROR_BUDGET_MB_DEFAULT (:27)
GATE_MAX_NUM_SEQS = 16  # benchmarks/bench_gate.py:224
GATE_MAX_MODEL_LEN = 2048  # benchmarks/bench_gate.py:223

# --- b8 case shape, pinned ------------------------------------------------
B8_SEQS = 8
B8_PROMPT_TOKENS = 128
B8_GENERATED_TOKENS = 16
B8_EXTENT = B8_PROMPT_TOKENS + B8_GENERATED_TOKENS  # 144 <= 160

# --- the constants under test --------------------------------------------
PER_TOKEN = 2 * LAYERS * KV_HEADS * HEAD_DIM * DTYPE.itemsize  # 229_376
ROW_BYTES = ROW_TOKENS * PER_TOKEN  # 36_700_160 == 35.0 MiB
B8_THRESHOLD_MB = 280  # first budget giving b8 a mirror
B8_SHORT_MB = 279  # 1 MiB less -> 7 rows -> b8 gets no mirror at all


# --------------------------------------------------------------- fixtures
class _ViewRecorder:
    """Stands in for a tensor: records shape, tolerates ``[0, layer_id]``."""

    def __init__(self, shape):
        self.shape = tuple(shape)
        self.slices = []

    def __getitem__(self, index):
        self.slices.append(index)
        return _ViewRecorder(self.shape[1:])


class _RecordingEmpty:
    """Replacement for ``torch.empty`` that records shapes, never allocates."""

    def __init__(self):
        self.calls = []

    def __call__(self, *shape, **kwargs):
        if len(shape) == 1 and isinstance(shape[0], (tuple, list)):
            shape = tuple(shape[0])
        self.calls.append((tuple(shape), dict(kwargs)))
        return _ViewRecorder(shape)

    @property
    def shapes(self):
        return [shape for shape, _ in self.calls]


class _FakeConfig:
    def __init__(self, max_num_seqs=GATE_MAX_NUM_SEQS, max_model_len=GATE_MAX_MODEL_LEN):
        self.max_num_seqs = max_num_seqs
        self.max_model_len = max_model_len
        self.dtype = DTYPE


class _FakeModule:
    k_mirror = None
    v_mirror = None


class _FakeModel:
    def __init__(self, layers=LAYERS):
        self._modules = [_FakeModule() for _ in range(layers)]

    def modules(self):
        return iter(self._modules)


class _Seq:
    """Minimal Sequence: plan_kv_mirror only reads these five fields."""

    def __init__(self, seq_id, num_cached_tokens=0, num_scheduled_tokens=B8_PROMPT_TOKENS):
        self.seq_id = seq_id
        self.is_finished = False
        self.num_cached_tokens = num_cached_tokens
        self.num_scheduled_tokens = num_scheduled_tokens
        self.block_table = [] if num_cached_tokens == 0 else [0]


def _config_candidates():
    """Where the gate's model config lives, most explicit first."""
    env_dir = os.environ.get("MINI_VLLM_GATE_MODEL")
    here = Path(__file__).resolve().parent
    if env_dir:
        yield Path(env_dir) / "config.json"
    yield here.parent / "models" / "Qwen3-0.6B" / "config.json"
    yield Path("/data/home/lucasbai/models/Qwen3-0.6B/config.json")


def _gate_config_path():
    for candidate in _config_candidates():
        if candidate.is_file():
            return candidate
    return None


def _gate_hf_config():
    """The hf_config the runner would see, derived the way model_runner does.

    Reads the real Qwen3-0.6B config.json when it is on this host; otherwise
    falls back to the literals above (same file, pinned in this module so a
    host without the checkpoint still pins the arithmetic).
    """
    path = _gate_config_path()
    if path is None:
        return SimpleNamespace(
            num_hidden_layers=LAYERS,
            num_key_value_heads=KV_HEADS,
            hidden_size=HIDDEN_SIZE,
            num_attention_heads=ATTN_HEADS,
            head_dim=HEAD_DIM,
        ), None
    raw = json.loads(path.read_text())
    return SimpleNamespace(
        num_hidden_layers=raw["num_hidden_layers"],
        num_key_value_heads=raw["num_key_value_heads"],
        hidden_size=raw["hidden_size"],
        num_attention_heads=raw["num_attention_heads"],
        head_dim=raw.get("head_dim"),
    ), path


def _kv_heads_and_head_dim(hf_config, world_size=1):
    """Exactly model_runner.py:175-178 (allocate_kv_cache's derivation)."""
    num_kv_heads = hf_config.num_key_value_heads // world_size
    head_dim = getattr(hf_config, "head_dim", None) or (
        hf_config.hidden_size // hf_config.num_attention_heads
    )
    return num_kv_heads, head_dim


def _per_token(hf_config, num_kv_heads, head_dim):
    """Exactly model_runner.py:266-272."""
    return (
        2
        * hf_config.num_hidden_layers
        * num_kv_heads
        * head_dim
        * _FakeConfig().dtype.itemsize
    )


def _make_runner(max_num_seqs=GATE_MAX_NUM_SEQS, hf_config=None):
    runner = object.__new__(ModelRunner)
    runner.enforce_eager = True
    runner.device = "cpu"
    runner.config = _FakeConfig(max_num_seqs)
    runner.hf_config = hf_config or _gate_hf_config()[0]
    runner.model = _FakeModel()
    # Mirrors __init__ (model_runner.py:56-64); allocate_kv_mirror only sets
    # kv_mirror/mirror_stride/mirror_seqs and the three row lists.
    runner.kv_mirror = None
    runner.mirror_stride = 0
    runner.mirror_seqs = 0
    runner._mirror_plan = None
    runner._mirror_row_of = {}
    runner._mirror_row_seq = []
    runner._mirror_filled = []
    runner._mirror_last_use = []
    runner._mirror_step = 0
    return runner


def _allocate(monkeypatch, budget_mb, max_num_seqs=GATE_MAX_NUM_SEQS):
    """Run the real allocator with a fake torch.empty; return (runner, recorder)."""
    monkeypatch.setenv("MINI_VLLM_KV_MIRROR_MB", str(budget_mb))
    monkeypatch.delenv("MINI_VLLM_KV_MIRROR_MAXLEN", raising=False)
    recorder = _RecordingEmpty()
    monkeypatch.setattr(torch, "empty", recorder)
    runner = _make_runner(max_num_seqs)
    num_kv_heads, head_dim = _kv_heads_and_head_dim(runner.hf_config)
    runner.allocate_kv_mirror(num_kv_heads, head_dim)
    return runner, recorder


# ------------------------------------------------------------ 1. geometry
def test_per_token_is_derived_from_the_gate_model_config():
    """per_token must come out of the config, and equal the pinned 229_376 B."""
    hf_config, path = _gate_hf_config()
    num_kv_heads, head_dim = _kv_heads_and_head_dim(hf_config)
    per_token = _per_token(hf_config, num_kv_heads, head_dim)

    # The geometry this file budgets against, whether read from disk or pinned.
    assert (hf_config.num_hidden_layers, num_kv_heads, head_dim) == (LAYERS, KV_HEADS, HEAD_DIM), (
        f"gate geometry drifted: {(hf_config.num_hidden_layers, num_kv_heads, head_dim)} "
        f"(config source: {path})"
    )
    # Loud tie: per_token is a literal in every other lane's arithmetic; if the
    # model config and this constant ever disagree, fail here rather than
    # silently re-deriving a different row size.
    assert per_token == PER_TOKEN == 229_376, (
        f"per_token drifted: derived {per_token}, pinned {PER_TOKEN}"
    )
    # Row width is model_runner's own constant, not a local choice.
    assert ModelRunner.MIRROR_MAX_LEN_DEFAULT == ROW_TOKENS == 160
    assert ROW_BYTES == ROW_TOKENS * PER_TOKEN == 35 * MIB == 36_700_160


@pytest.mark.skipif(_gate_config_path() is None, reason="Qwen3-0.6B config.json not on this host")
def test_gate_config_on_disk_matches_pinned_geometry():
    """Guard the literals above against the checkpoint actually on disk."""
    hf_config, path = _gate_hf_config()
    assert path is not None
    assert hf_config.num_hidden_layers == LAYERS
    assert hf_config.num_key_value_heads == KV_HEADS
    assert hf_config.head_dim == HEAD_DIM
    # model_runner.py:176-178 prefers the declared ``head_dim`` and only falls
    # back to hidden_size // num_attention_heads.  For Qwen3-0.6B those differ
    # (declared 128 vs fallback 1024 // 16 == 64), so a config that dropped
    # head_dim would HALVE per_token and double the row count.  Pin that the
    # declared field is what the budget actually uses.
    raw = json.loads(Path(path).read_text())
    assert raw.get("head_dim") == HEAD_DIM
    assert raw["hidden_size"] // raw["num_attention_heads"] == 64 != HEAD_DIM


# ------------------------------------------------- 2. the 280 / 279 boundary
def test_b8_boundary_arithmetic_is_exact_at_280_mib(monkeypatch):
    """280.0 MiB is exactly 8 rows; 279 MiB is exactly one MiB short -> 7."""
    assert B8_THRESHOLD_MB * MIB == 293_601_280 == B8_SEQS * ROW_BYTES
    assert B8_SHORT_MB * MIB == 292_552_704 == B8_SEQS * ROW_BYTES - MIB
    assert (B8_THRESHOLD_MB * MIB) // ROW_BYTES == 8
    assert (B8_SHORT_MB * MIB) // ROW_BYTES == 7

    # ... and the shipped code agrees with that independent arithmetic.
    runner_280, _ = _allocate(monkeypatch, B8_THRESHOLD_MB)
    runner_279, _ = _allocate(monkeypatch, B8_SHORT_MB)
    assert runner_280.mirror_seqs == 8
    assert runner_279.mirror_seqs == 7
    # A single MiB decides it: 279 is still >= 2 rows, so nothing declines.
    assert runner_279.kv_mirror is not None, (
        "279 MiB must still allocate a 7-row mirror; the failure mode is a "
        "silent per-batch bail, not a declined allocation"
    )

    # The shipped 300 MiB default clears the cliff by 20 MiB (0.57 of a row),
    # and can never reach 9 rows (315 MiB) -- so 300 and 280 behave identically
    # for b8, and the headroom is thin by construction.
    assert ModelRunner.MIRROR_BUDGET_MB_DEFAULT == SHIPPED_BUDGET_MB
    assert (SHIPPED_BUDGET_MB * MIB) // ROW_BYTES == 8
    assert 9 * ROW_BYTES > SHIPPED_BUDGET_MB * MIB
    assert SHIPPED_BUDGET_MB - B8_THRESHOLD_MB == 20 < 35
    runner_300, _ = _allocate(monkeypatch, SHIPPED_BUDGET_MB)
    assert runner_300.mirror_seqs == 8


# ------------------------------------------------------ 3. allocated shapes
def test_budget_280_mib_allocates_exactly_eight_rows(monkeypatch):
    runner, recorder = _allocate(monkeypatch, B8_THRESHOLD_MB)

    assert recorder.shapes == [(2, LAYERS, B8_SEQS, ROW_TOKENS, KV_HEADS, HEAD_DIM)], (
        f"280 MiB must request an 8-row mirror, got {recorder.shapes}"
    )
    shape, kwargs = recorder.calls[0]
    assert kwargs["dtype"] is DTYPE and kwargs["device"] == "cpu"
    # Total bytes of the requested buffer pin per_token end-to-end: 8 * 35 MiB.
    numel = 1
    for dim in shape:
        numel *= dim
    assert numel * kwargs["dtype"].itemsize == B8_SEQS * ROW_BYTES == 280 * MIB
    assert runner.mirror_stride == ROW_TOKENS == 160
    assert len(runner._mirror_row_seq) == B8_SEQS


def test_budget_279_mib_allocates_seven_rows(monkeypatch):
    runner, recorder = _allocate(monkeypatch, B8_SHORT_MB)

    assert recorder.shapes == [(2, LAYERS, B8_SEQS - 1, ROW_TOKENS, KV_HEADS, HEAD_DIM)], (
        f"279 MiB must request a 7-row mirror, got {recorder.shapes}"
    )
    assert runner.mirror_seqs == 7
    assert runner.mirror_stride == ROW_TOKENS
    assert len(runner._mirror_row_seq) == 7


# -------------------------------------------- 4. the wholesale bail, pinned
def test_eight_sequences_on_seven_rows_get_zero_mirror(monkeypatch):
    """rows=7 < 8 seqs must drop the mirror for the WHOLE batch (no partial)."""
    runner, _ = _allocate(monkeypatch, B8_SHORT_MB)
    assert runner.mirror_seqs == 7
    seqs = [_Seq(i) for i in range(B8_SEQS)]
    assert len(seqs) > runner.mirror_seqs  # the condition at :370

    runner.plan_kv_mirror(seqs, is_prefill=True)

    # model_runner.py:370-371 returns before touching any row, so the single
    # consumer guard in prepare_prefill/prepare_decode (``if plan is not None``,
    # :467/:500) leaves mirror_index None and attention takes the paged gather.
    # If a future edit turns this into a partial mirror (serve 7 of 8, gather 1),
    # this assert fires and forces that change to be deliberate.
    assert runner._mirror_plan is None, "rows=7 with 8 seqs must bail wholesale"
    assert runner._mirror_row_of == {}, "the bail must not reserve rows for a partial mirror"
    assert runner._mirror_row_seq == [None] * 7, "the bail must not write any mirror row"
    assert runner._mirror_step == 0, "the bail must not count as a mirror step"

    # Positive controls: the same 7-row mirror DOES serve a 7-sequence batch,
    # and the 8-row mirror at 280 MiB DOES serve the b8 batch -- so the abort
    # above is the batch-size cliff, not a broken plan in general.
    runner7, _ = _allocate(monkeypatch, B8_SHORT_MB)
    runner7.plan_kv_mirror([_Seq(i) for i in range(7)], is_prefill=True)
    assert runner7._mirror_plan is not None and len(runner7._mirror_plan) == 7

    runner8, _ = _allocate(monkeypatch, B8_THRESHOLD_MB)
    assert runner8.mirror_seqs == B8_SEQS
    runner8.plan_kv_mirror([_Seq(i) for i in range(B8_SEQS)], is_prefill=True)
    assert runner8._mirror_plan is not None and len(runner8._mirror_plan) == B8_SEQS
    rows = {row for row, _start, _end in runner8._mirror_plan.values()}
    assert rows == set(range(B8_SEQS)), f"the b8 batch must own 8 distinct rows, got {rows}"
    assert all(end == B8_PROMPT_TOKENS <= ROW_TOKENS for _row, _start, end in runner8._mirror_plan.values())
    # b8's real max extent (128 prompt + 16 generated = 144) fits the 160 stride.
    assert B8_EXTENT == 144 <= runner8.mirror_stride == ROW_TOKENS

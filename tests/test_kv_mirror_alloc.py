"""Pin the two silent behaviours of ``ModelRunner.allocate_kv_mirror``.

Both tests exercise the real method with an uninitialised runner
(``object.__new__``) and a fake ``torch.empty`` that records the requested
shape instead of materialising the 4 GiB buffer, so they are fast and
allocation-free while still running the shipped arithmetic.

Constants (fp32, 28 layers, 16 KV heads, head_dim 128, 160-token row):
    per_token  = 2 * 28 * 16 * 128 * 4 = 458_752 B
    one row    = 160 * 458_752         = 73_400_320 B = 70 MiB exactly
"""

import torch

from mini_vllm.engine.model_runner import ModelRunner

# Geometry of the constant model this lane budgets against.
LAYERS = 28
KV_HEADS = 16
HEAD_DIM = 128
DTYPE = torch.float32
PER_TOKEN = 2 * LAYERS * KV_HEADS * HEAD_DIM * DTYPE.itemsize  # 458_752
ROW_BYTES = 160 * PER_TOKEN  # 73_400_320 B == 70 MiB exactly
MIB = 2**20


class _ViewRecorder:
    """Stands in for a tensor: records shape, tolerates ``[0, layer_id]``."""

    def __init__(self, shape):
        self.shape = tuple(shape)
        self.slices = []

    def __getitem__(self, index):
        view = _ViewRecorder(self.shape[1:])
        self.slices.append(index)
        return view


class _RecordingEmpty:
    """Replacement for ``torch.empty`` that records shapes, never allocates."""

    def __init__(self):
        self.calls = []  # list[tuple[tuple[int, ...], dict]]

    def __call__(self, *shape, **kwargs):
        if len(shape) == 1 and isinstance(shape[0], (tuple, list)):
            shape = tuple(shape[0])
        self.calls.append((tuple(shape), dict(kwargs)))
        return _ViewRecorder(shape)

    @property
    def shapes(self):
        return [shape for shape, _ in self.calls]


class _FakeConfig:
    def __init__(self, max_num_seqs, max_model_len=4096):
        self.max_num_seqs = max_num_seqs
        self.max_model_len = max_model_len
        self.dtype = DTYPE


class _FakeHFConfig:
    num_hidden_layers = LAYERS


class _FakeModule:
    """Attention stand-in exposing the mirror attributes the loop looks for."""

    k_mirror = None
    v_mirror = None


class _FakeModel:
    def __init__(self, layers=LAYERS):
        self._modules = [_FakeModule() for _ in range(layers)]

    def modules(self):
        return iter(self._modules)


def _make_runner(max_num_seqs):
    """Real ModelRunner instance, stubbed attributes, no model load."""
    runner = object.__new__(ModelRunner)
    runner.enforce_eager = True
    runner.config = _FakeConfig(max_num_seqs)
    runner.hf_config = _FakeHFConfig()
    runner.device = "cpu"
    runner.model = _FakeModel()
    return runner


def test_budget_clamps_rows_to_max_num_seqs(monkeypatch):
    """A budget worth 58 rows must still request only ``max_num_seqs`` rows."""
    max_num_seqs = 32
    budget_mb = 4096
    monkeypatch.setenv("MINI_VLLM_KV_MIRROR_MB", str(budget_mb))
    monkeypatch.delenv("MINI_VLLM_KV_MIRROR_MAXLEN", raising=False)

    unclamped = (budget_mb * MIB) // ROW_BYTES
    assert unclamped == 58, f"budget arithmetic drifted: {unclamped} rows, want 58"
    assert unclamped > max_num_seqs, "precondition: the clamp must actually bind"

    recorder = _RecordingEmpty()
    monkeypatch.setattr(torch, "empty", recorder)
    runner = _make_runner(max_num_seqs)

    runner.allocate_kv_mirror(KV_HEADS, HEAD_DIM)

    # 58 rows fit the budget but the clamp caps at max_num_seqs, so the only
    # requested buffer is (2, layers, 32, 160, kv_heads, head_dim).
    assert recorder.shapes == [(2, LAYERS, max_num_seqs, 160, KV_HEADS, HEAD_DIM)], (
        f"expected the clamped mirror shape, got {recorder.shapes}"
    )
    assert runner.mirror_seqs == max_num_seqs
    assert runner.mirror_stride == 160
    assert len(runner._mirror_row_seq) == max_num_seqs
    assert len(runner._mirror_filled) == max_num_seqs
    assert len(runner._mirror_last_use) == max_num_seqs


def test_one_row_budget_allocates_nothing(monkeypatch):
    """70 MiB fits exactly one row; a one-row mirror is useless, so skip it."""
    monkeypatch.delenv("MINI_VLLM_KV_MIRROR_MAXLEN", raising=False)
    assert ROW_BYTES == 70 * MIB, "one 160-token row must be exactly 70 MiB"

    # 70 MiB -> floor(1.0) == 1 row -> early return, no allocation at all.
    monkeypatch.setenv("MINI_VLLM_KV_MIRROR_MB", "70")
    recorder = _RecordingEmpty()
    monkeypatch.setattr(torch, "empty", recorder)
    runner = _make_runner(max_num_seqs=32)

    runner.allocate_kv_mirror(KV_HEADS, HEAD_DIM)

    assert recorder.shapes == [], (
        f"a one-row mirror must not be allocated, got {recorder.shapes}"
    )
    assert getattr(runner, "kv_mirror", None) is None
    assert getattr(runner, "mirror_stride", None) is None
    assert getattr(runner, "mirror_seqs", None) is None
    # 71 MiB still floors to 1 row (the next real boundary is 140 MiB), so the
    # silent return covers the whole (70, 140) MiB interval, not a knife edge.
    assert (71 * MIB) // ROW_BYTES == 1

    # 140 MiB is the first budget that fits two rows -> allocation happens.
    monkeypatch.setenv("MINI_VLLM_KV_MIRROR_MB", "140")
    recorder = _RecordingEmpty()
    monkeypatch.setattr(torch, "empty", recorder)
    runner = _make_runner(max_num_seqs=32)

    runner.allocate_kv_mirror(KV_HEADS, HEAD_DIM)

    assert recorder.shapes == [(2, LAYERS, 2, 160, KV_HEADS, HEAD_DIM)], (
        f"two rows must allocate, got {recorder.shapes}"
    )
    assert runner.mirror_seqs == 2
    assert len(runner._mirror_row_seq) == 2

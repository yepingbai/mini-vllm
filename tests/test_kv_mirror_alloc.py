"""Pin the two silent behaviours of ``ModelRunner.allocate_kv_mirror``.

Both tests exercise the real method with an uninitialised runner
(``object.__new__``) and a fake ``torch.empty`` that records the requested
shape instead of materialising the 4 GiB buffer, so they are fast and
allocation-free while still running the shipped arithmetic.

Constants (fp32, 28 layers, 8 KV heads, head_dim 128, 160-token row):
    per_token  = 2 * 28 * 8 * 128 * 4 = 229_376 B
    one row    = 160 * 229_376        = 36_700_160 B = 35.0 MiB exactly

``num_key_value_heads`` is 8 for Qwen3-0.6B even though ``num_attention_heads``
is 16 (models/Qwen3-0.6B/config.json; ``ModelRunner`` reads the former).  This
file used to pin 16, which doubles every derived byte count and halves every row
count: it claimed 4 rows at the shipped 300 MiB default while the runner
allocated 8, i.e. a full b8 gate batch.  tests/test_kv_mirror_budget.py pins the
same geometry from the budget side, so the two files must agree.
"""

import torch

from mini_vllm.engine.model_runner import ModelRunner

# Geometry of the constant model this lane budgets against.
LAYERS = 28
KV_HEADS = 8
HEAD_DIM = 128
DTYPE = torch.float32
PER_TOKEN = 2 * LAYERS * KV_HEADS * HEAD_DIM * DTYPE.itemsize  # 229_376
ROW_BYTES = 160 * PER_TOKEN  # 36_700_160 B == 35.0 MiB exactly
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
    """A budget worth 117 rows must still request only ``max_num_seqs`` rows."""
    max_num_seqs = 32
    budget_mb = 4096
    monkeypatch.setenv("MINI_VLLM_KV_MIRROR_MB", str(budget_mb))
    monkeypatch.delenv("MINI_VLLM_KV_MIRROR_MAXLEN", raising=False)

    unclamped = (budget_mb * MIB) // ROW_BYTES
    assert unclamped == 117, f"budget arithmetic drifted: {unclamped} rows, want 117"
    assert unclamped > max_num_seqs, "precondition: the clamp must actually bind"

    recorder = _RecordingEmpty()
    monkeypatch.setattr(torch, "empty", recorder)
    runner = _make_runner(max_num_seqs)

    runner.allocate_kv_mirror(KV_HEADS, HEAD_DIM)

    # 117 rows fit the budget but the clamp caps at max_num_seqs, so the only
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
    """35 MiB fits exactly one row; a one-row mirror is useless, so skip it."""
    monkeypatch.delenv("MINI_VLLM_KV_MIRROR_MAXLEN", raising=False)
    assert ROW_BYTES == 35 * MIB, "one 160-token row must be exactly 35.0 MiB"

    # 35 MiB -> floor(1.0) == 1 row -> early return, no allocation at all.
    monkeypatch.setenv("MINI_VLLM_KV_MIRROR_MB", "35")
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
    # 69 MiB still floors to 1 row (the next real boundary is 70 MiB), so the
    # silent return covers the whole (35, 70) MiB interval, not a knife edge.
    assert (69 * MIB) // ROW_BYTES == 1

    # 70 MiB is the first budget that fits two rows -> allocation happens.
    monkeypatch.setenv("MINI_VLLM_KV_MIRROR_MB", "70")
    recorder = _RecordingEmpty()
    monkeypatch.setattr(torch, "empty", recorder)
    runner = _make_runner(max_num_seqs=32)

    runner.allocate_kv_mirror(KV_HEADS, HEAD_DIM)

    assert recorder.shapes == [(2, LAYERS, 2, 160, KV_HEADS, HEAD_DIM)], (
        f"two rows must allocate, got {recorder.shapes}"
    )
    assert runner.mirror_seqs == 2
    assert len(runner._mirror_row_seq) == 2


def test_geometry_constants_describe_the_shipped_gate_model():
    """The pins above must describe the model the timing gate actually runs.

    This is the evidence side of the same fact the two behaviour tests exercise:
    if the constants drift back to the attention-head count, every byte literal
    doubles and the row counts halve again, and the file silently starts
    claiming that the shipped 300 MiB default cannot cover a b8 batch.
    """
    assert KV_HEADS == 8, "Qwen3-0.6B has num_attention_heads=16 but num_key_value_heads=8"
    assert PER_TOKEN == 2 * LAYERS * 8 * HEAD_DIM * DTYPE.itemsize == 229_376
    assert ROW_BYTES == 160 * PER_TOKEN == 36_700_160 == 35 * MIB

    # The shipped default (ModelRunner.MIRROR_BUDGET_MB_DEFAULT) is exactly the
    # b8 gate batch, with 20 MiB spare; one row short deletes the mirror wholesale.
    budget_bytes = ModelRunner.MIRROR_BUDGET_MB_DEFAULT * MIB
    assert budget_bytes // ROW_BYTES == 8
    assert 8 * ROW_BYTES <= budget_bytes < 9 * ROW_BYTES
    # ... and the cliff is 8 rows wide, not a dial: one MiB less is 7 rows, which
    # is one short of the batch and therefore no mirror at all (model_runner.py:370).
    assert (8 * ROW_BYTES - MIB) // ROW_BYTES == 7

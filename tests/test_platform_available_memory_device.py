"""``available_memory_bytes`` must report the memory of the device it is asked about.

``is_cuda(device=None)`` is ``str(device).startswith("cuda")`` and ``str(None)``
is ``"None"``, so the no-argument call was always False: the CUDA branch
(``torch.cuda.mem_get_info``) was unreachable dead code, and a GPU caller was
told about host RAM instead of VRAM.  The function also took no device argument
at all, so the bug could not even be exercised.  Measured before the fix: with a
simulated 16 GiB GPU it returned 45.0 GiB of host ``MemAvailable``.
"""

import pytest

from mini_vllm.config import Config
from mini_vllm.platform import available_memory_bytes

GIB = 2**30
BLOCK_BYTES = 16384
SIMULATED_FREE = 16 * GIB


@pytest.fixture()
def fake_cuda(monkeypatch):
    monkeypatch.setattr("torch.cuda.is_available", lambda: True)
    monkeypatch.setattr(
        "torch.cuda.mem_get_info", lambda *args, **kwargs: (SIMULATED_FREE, 24 * GIB)
    )
    return SIMULATED_FREE


def test_available_memory_follows_the_requested_device(fake_cuda, monkeypatch):
    host_before = available_memory_bytes()

    assert available_memory_bytes("cuda") == SIMULATED_FREE
    assert available_memory_bytes("cuda:0") == SIMULATED_FREE

    # The CPU / default path must stay bit-for-bit what it was: no device, an
    # explicit None and an explicit "cpu" all mean this host's RAM.
    assert available_memory_bytes() == host_before
    assert available_memory_bytes(None) == host_before
    assert available_memory_bytes("cpu") == host_before
    assert host_before != SIMULATED_FREE


def test_config_bound_uses_the_device_basis(tiny_model, fake_cuda):
    """A GPU config must be bounded by VRAM, not by the host's 45 GiB."""
    with pytest.raises(ValueError) as excinfo:
        Config(
            tiny_model,
            device="cuda",
            max_model_len=256,
            kvcache_block_size=32,
            num_kvcache_blocks=10_000_000,
            dtype="float32",
            enforce_eager=True,
        )
    message = str(excinfo.value)
    assert "16.0 GiB available" in message
    assert f"num_kvcache_blocks <= {SIMULATED_FREE // 2 // BLOCK_BYTES}" in message
    assert "45.0 GiB" not in message

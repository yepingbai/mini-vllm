# cycle 180002 — gate shape: change is outside the timed loop (no gate burned)

Approved proposal: `lin-180002` (loader shard integrity).

## Why no gate run
The single variable is the phase-1 validation in `mini_vllm/utils/loader.py:load_model`.
Its only caller is `mini_vllm/engine/model_runner.py:81`, inside worker
construction, which runs exactly once before the first request is scheduled.
Nothing in the decode/prefill/steps path is touched, so `perf_index` is 1.0000
by construction and the gate cannot produce an acceptance (`>=1.03`).
Per the cycle escape clause, a round with only a sub-bar ceiling records the
reason instead of burning gate time.

## Evidence
- `git diff --name-only` for this cycle: `mini_vllm/utils/loader.py`,
  `tests/test_loader_shard_integrity.py`, `README.md`, `docs/TEAM_PROTOCOL.md`.
  No file under `mini_vllm/layers/`, `mini_vllm/engine/scheduler.py`,
  `mini_vllm/engine/block_manager.py`, `mini_vllm/engine/model_runner.py`.
- `grep -rn 'load_model' mini_vllm/` -> import at `model_runner.py:17`, call at
  `model_runner.py:81` only.
- Bite proof: reverting only `mini_vllm/utils/loader.py` gives
  `1 failed, 4 passed` (`test_zero_fused_shards_is_refused_not_warned` fails);
  with the fix `5 passed`.
- Full suite with the fix: `447 passed`.

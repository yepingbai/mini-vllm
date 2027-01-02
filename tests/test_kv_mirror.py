"""The dense decode mirror must be a pure optimisation: bit-identical output,
and a gather fallback everywhere the window cannot cover the context.

Two contracts, both model-free (no weights are loaded):
  1. layer: store_kvcache + _naive_decode with a mirror are bit-equal to the
     paged gather, the zero-copy branch is really taken (proved by poisoning the
     block table), and short windows / no mirror fall back to the gather;
  2. planner: plan_kv_mirror assigns rows per sequence, releases them on finish
     and abort, rebuilds a reused row from the paged cache, and refuses contexts
     longer than the stride or batches wider than the row count.

Converted from the lane's script; the section boundaries are its own.
"""

import torch

import mini_vllm.layers.attention as A
from mini_vllm.engine.model_runner import ModelRunner
from mini_vllm.engine.sequence import Sequence, SequenceStatus
from mini_vllm.utils.context import Context

H, D, BS, NB = 8, 8, 32, 128
Hq = 16
STRIDE, ROWS = 160, 8


def test_layer_mirror_is_bit_exact_and_falls_back():
    nb_needed = (144 + BS - 1) // BS
    torch.manual_seed(0)
    k_cache = torch.randn(NB, BS, H, D)
    v_cache = torch.randn(NB, BS, H, D)
    B, L = 8, 144
    nb_needed = (L + BS - 1) // BS
    block_tables = torch.stack([torch.arange(i * nb_needed, (i + 1) * nb_needed) for i in range(B)])
    q = torch.randn(B, Hq, D)

    mirror = [torch.zeros(ROWS, STRIDE, H, D), torch.zeros(ROWS, STRIDE, H, D)]

    # Write the prompt through the real store path in both layouts.
    slots, midx = [], []
    for i in range(B):
        for pos in range(L):
            slots.append(int(block_tables[i, pos // BS]) * BS + pos % BS)
            midx.append(i * STRIDE + pos)
    slots = torch.tensor(slots, dtype=torch.int32)
    midx = torch.tensor(midx, dtype=torch.int32)
    key = torch.randn(len(slots), H, D)
    value = torch.randn(len(slots), H, D)
    k_paged, v_paged = k_cache.clone(), v_cache.clone()
    A.store_kvcache(key, value, k_paged, v_paged, slots, mirror[0], mirror[1], midx)

    ctx = Context(is_prefill=False, context_lens=torch.tensor([L] * B, dtype=torch.int32),
                  block_tables=block_tables.to(torch.int32), mirror_index=midx)
    ref = A._naive_decode(q, k_paged, v_paged, ctx)
    got = A._naive_decode(q, k_paged, v_paged, ctx, mirror[0], mirror[1])
    assert torch.equal(ref, got), "mirror decode output differs from gather"
    # gather == what is in the paged cache, for the same slots
    ids = block_tables.to(torch.long)
    assert torch.equal(mirror[0][:B, :L], k_paged[ids].reshape(B, -1, H, D)[:, :L])
    print("PASS layer: bit-exact mirror vs gather,", torch.equal(mirror[0][:B, :L],
          k_paged[ids].reshape(B, -1, H, D)[:, :L]))

    # Prove the mirror branch was taken: a destroyed block table cannot be read.
    poison = Context(is_prefill=False, context_lens=torch.tensor([L] * B, dtype=torch.int32),
                     block_tables=torch.full((B, nb_needed), -1, dtype=torch.int32), mirror_index=midx)
    poisoned = A._naive_decode(q, k_paged, v_paged, poison, mirror[0], mirror[1])
    assert torch.equal(ref, poisoned), "mirror branch not taken (block table still consulted)"
    print("PASS layer: zero-copy branch taken (block table poisoned, output unchanged)")

    # Ragged context: shorter rows are masked, still bit-exact.
    lens = [144, 100, 144, 64, 144, 129, 144, 7]
    mask_ctx = Context(is_prefill=False, context_lens=torch.tensor(lens, dtype=torch.int32),
                       block_tables=block_tables.to(torch.int32), mirror_index=midx)
    ref_r = A._naive_decode(q, k_paged, v_paged, mask_ctx)
    got_r = A._naive_decode(q, k_paged, v_paged, mask_ctx, mirror[0], mirror[1])
    assert torch.equal(ref_r, got_r)
    print("PASS layer: ragged lengths bit-exact")

    # Window too small (stride 128 < 144): must fall back, not read past the row.
    small = [torch.zeros(ROWS, 128, H, D), torch.zeros(ROWS, 128, H, D)]
    small[0].fill_(float("nan"))  # any read would poison the output
    small[1].fill_(float("nan"))
    fb = A._naive_decode(q, k_paged, v_paged, ctx, small[0], small[1])
    assert torch.equal(ref, fb), "short mirror did not fall back to the gather"
    print("PASS layer: short window falls back to gather")

    # mirror_index None (disabled / not written this step): gather, no NaNs.
    none_ctx = Context(is_prefill=False, context_lens=torch.tensor([L] * B, dtype=torch.int32),
                       block_tables=block_tables.to(torch.int32), mirror_index=None)
    assert torch.equal(ref, A._naive_decode(q, k_paged, v_paged, none_ctx, small[0], small[1]))
    print("PASS layer: mirror_index None -> gather")


def test_non_identity_rows_are_gathered_in_batch_order():
    """A hole in the row set must not shift every later sequence's K/V.

    Mirror rows are owned per sequence, so when the sequence on row 3 finishes
    the next batch owns rows ``0,1,2,4,5,6,7``.  Slicing the first ``batch``
    rows then reads row 3 (a released row) for batch entry 3 and row 6 for
    entry 6, silently feeding one sequence the K/V of another.  ``mirror_rows``
    carries the real row list, and decode must gather in that order.
    """
    torch.manual_seed(3)
    k_cache = torch.randn(NB, BS, H, D)
    v_cache = torch.randn(NB, BS, H, D)
    B, L = 7, 12
    rows = [0, 1, 2, 4, 5, 6, 7]
    nb_needed = (L + BS - 1) // BS
    block_tables = torch.stack([torch.arange(i * nb_needed, (i + 1) * nb_needed) for i in range(B)])
    q = torch.randn(B, Hq, D)
    mirror = [torch.zeros(ROWS, STRIDE, H, D), torch.zeros(ROWS, STRIDE, H, D)]

    slots, midx = [], []
    for i in range(B):
        for pos in range(L):
            slots.append(int(block_tables[i, pos // BS]) * BS + pos % BS)
            midx.append(rows[i] * STRIDE + pos)
    slots = torch.tensor(slots, dtype=torch.int32)
    midx = torch.tensor(midx, dtype=torch.int32)
    key = torch.randn(len(slots), H, D)
    value = torch.randn(len(slots), H, D)
    k_paged, v_paged = k_cache.clone(), v_cache.clone()
    A.store_kvcache(key, value, k_paged, v_paged, slots, mirror[0], mirror[1], midx)

    ctx = Context(
        is_prefill=False,
        context_lens=torch.tensor([L] * B, dtype=torch.int32),
        block_tables=block_tables.to(torch.int32),
        mirror_index=midx,
        mirror_rows=torch.tensor(rows, dtype=torch.long),
    )
    ref = A._naive_decode(q, k_paged, v_paged, ctx)
    got = A._naive_decode(q, k_paged, v_paged, ctx, mirror[0], mirror[1])
    assert torch.equal(ref, got), "row-gathered mirror decode differs from the gather"

    # The bug this pins: without the row list the first-B slice is read, so the
    # output differs.  If this ever stops differing the test has gone vacuous.
    identity_ctx = Context(
        is_prefill=False,
        context_lens=ctx.context_lens,
        block_tables=ctx.block_tables,
        mirror_index=midx,
        mirror_rows=None,
    )
    shifted = A._naive_decode(q, k_paged, v_paged, identity_ctx, mirror[0], mirror[1])
    assert not torch.equal(shifted, ref), "non-identity row map was not detected"
    print("PASS layer: non-identity row map gathered in batch order")


# --------------------------------------------------------------------------- #
# 2. planner-level (a real ModelRunner instance, no model/weights)
# --------------------------------------------------------------------------- #


def test_planner_assigns_rebuilds_releases_and_falls_back():
    nb_needed = (128 + BS - 1) // BS
    from mini_vllm.engine.model_runner import ModelRunner

    Sequence.set_block_size(BS)
    runner = ModelRunner.__new__(ModelRunner)
    runner.block_size = BS
    runner.kv_cache = torch.zeros(2, 28, NB, BS, H, D)
    runner.kv_mirror = torch.zeros(2, 28, ROWS, STRIDE, H, D)
    runner.mirror_stride, runner.mirror_seqs = STRIDE, ROWS
    runner._mirror_plan = None
    runner._mirror_row_of = {}
    runner._mirror_row_seq = [None] * ROWS
    runner._mirror_filled = [0] * ROWS
    runner._mirror_last_use = [0] * ROWS
    runner._mirror_step = 0

    # Fill the paged cache with real per-sequence data so the rebuild has a source.
    seqs = []
    for i in range(8):
        s = Sequence([1] * 128)
        s.block_table = list(range(i * nb_needed, (i + 1) * nb_needed))
        s.num_cached_tokens = 0
        s.num_scheduled_tokens = 128
        seqs.append(s)
        for pos in range(128):
            blk, off = s.block_table[pos // BS], pos % BS
            runner.kv_cache[0, :, blk, off] = torch.randn(28, H, D)
            runner.kv_cache[1, :, blk, off] = torch.randn(28, H, D)

    runner.plan_kv_mirror(seqs, True)
    assert runner._mirror_plan is not None and len(runner._mirror_plan) == 8
    assert runner._mirror_filled[:8] == [128] * 8
    print("PASS planner: prefill plan covers 8 rows x 128 tokens")

    # The prefill store runs through attention; emulate it and check rows match.
    key = torch.randn(8 * 128, H, D)
    value = torch.randn(8 * 128, H, D)
    slots, midx = [], []
    for i, s in enumerate(seqs):
        row = runner._mirror_plan[s.seq_id][0]
        for pos in range(128):
            slots.append(s.block_table[pos // BS] * BS + pos % BS)
            midx.append(row * STRIDE + pos)
    for layer in range(1):
        A.store_kvcache(key, value, runner.kv_cache[0, layer], runner.kv_cache[1, layer],
                        torch.tensor(slots, dtype=torch.int32),
                        runner.kv_mirror[0, layer], runner.kv_mirror[1, layer],
                        torch.tensor(midx, dtype=torch.int32))
    for i, s in enumerate(seqs):
        row = runner._mirror_plan[s.seq_id][0]
        ids = torch.tensor(s.block_table)
        got_row = runner.kv_mirror[0, 0, row, :128]
        ref_row = runner.kv_cache[0, 0][ids].reshape(-1, H, D)[:128]
        assert torch.equal(got_row, ref_row), f"row {row} mismatch"
    print("PASS planner: mirror row content == paged-cache row (layer 0)")

    # Decode plan: one token per seq at position len-1.
    for s in seqs:
        s.num_tokens += 1
        s.num_cached_tokens = len(s) - 1
        s.num_scheduled_tokens = 1
    runner.plan_kv_mirror(seqs, False)
    assert runner._mirror_plan is not None
    assert runner._mirror_filled == [129] * 8
    print("PASS planner: decode plan advances filled to 129")

    # Long context: 513 > stride -> whole step falls back.
    long_seq = Sequence([1] * 512)
    long_seq.block_table = list(range(32))
    long_seq.num_cached_tokens = 512
    long_seq.num_scheduled_tokens = 1
    runner.plan_kv_mirror([long_seq], False)
    assert runner._mirror_plan is None
    print("PASS planner: context 513 > stride 160 -> gather fallback")

    # Too many sequences -> fallback.
    wide = []
    for i in range(9):
        s = Sequence([1] * 4)
        s.block_table = [i]
        s.num_cached_tokens = 4
        s.num_scheduled_tokens = 1
        wide.append(s)
    runner.plan_kv_mirror(wide, False)
    assert runner._mirror_plan is None
    print("PASS planner: 9 seqs > 8 rows -> gather fallback")

    # Finish every seq: rows are released, then a fresh seq reuses one and is
    # rebuilt from the paged cache when it starts with a cached prefix.
    for s in seqs:
        s.status = SequenceStatus.FINISHED
    runner.plan_kv_mirror([], False)
    assert runner._mirror_row_of == {} and runner._mirror_row_seq == [None] * ROWS
    print("PASS planner: finished sequences release their rows")

    cached = Sequence([1] * 100)
    cached.block_table = list(range(4))
    cached.num_cached_tokens = 60
    cached.num_scheduled_tokens = 40
    before = runner.kv_mirror[0, :, 0, :60].clone()
    runner.plan_kv_mirror([cached], True)
    assert runner._mirror_plan is not None
    flat = runner.kv_cache[0, :, torch.tensor(cached.block_table)].reshape(28, -1, H, D)[:, :60]
    assert torch.equal(runner.kv_mirror[0, :, 0, :60], flat), "rebuild copy mismatch"
    assert not torch.equal(before, runner.kv_mirror[0, :, 0, :60])
    print("PASS planner: cached-prefix admission rebuilds row from the paged cache")

    # Chunked prefill: two chunks of one prompt keep the row contiguous.
    chunked = Sequence([1] * 128)
    chunked.block_table = list(range(4))
    for s_ in seqs:
        s_.status = SequenceStatus.FINISHED
    runner.plan_kv_mirror([], False)
    chunked.num_cached_tokens, chunked.num_scheduled_tokens = 0, 64
    runner.plan_kv_mirror([chunked], True)
    r0 = runner._mirror_plan[chunked.seq_id][0]
    assert runner._mirror_filled[r0] == 64
    chunked.num_cached_tokens, chunked.num_scheduled_tokens = 64, 64
    runner.plan_kv_mirror([chunked], True)
    assert runner._mirror_plan[chunked.seq_id] == (r0, 64, 128)
    print("PASS planner: chunked prefill appends to the same row")

    # Row recycling for sequences that were aborted, i.e. never marked finished.
    aborted = []
    for i in range(8):
        a = Sequence([1] * 8)
        a.block_table = [i + 8]
        a.num_cached_tokens, a.num_scheduled_tokens = 0, 8
        aborted.append(a)
    runner.plan_kv_mirror(aborted, True)
    assert runner._mirror_plan is not None
    for a in aborted:  # abort: dropped from the scheduler, status stays WAITING
        pass
    fresh = []
    for i in range(8):
        a = Sequence([1] * 8)
        a.block_table = [i + 16]
        a.num_cached_tokens, a.num_scheduled_tokens = 0, 8
        fresh.append(a)
    runner.plan_kv_mirror(fresh, True)
    assert runner._mirror_plan is not None, "aborted rows were never recycled"
    print("PASS planner: rows recycled after abort without a finish event")

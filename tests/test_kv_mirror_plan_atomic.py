"""``plan_kv_mirror`` must not commit a half-built plan.

Cycle 041554.  ``plan_kv_mirror`` walks the batch, and a sequence can fail *after*
earlier sequences were already bound: ``_mirror_row_of`` / ``_mirror_row_seq``
were written in the loop, ``_mirror_filled`` was a local copy committed only at
the end, ``_mirror_last_use`` was stamped in the loop, and ``_mirror_step`` had
already been advanced.  The three bail-outs therefore left the runner holding a
row bound to a sequence whose filled length is stale, which forces
``_rebuild_mirror_row`` on every later step of that sequence (and, on the
preemption/recompute path, can suppress a rebuild the row actually needs).

The fix stages every mutated field in a local shadow and commits the whole
state in one place at the end (reserve-then-commit), so every bail-out is a
true no-op.  These cases pin the invariant from the outside: read the runner's
public-ish bookkeeping after a failed plan and require it to be untouched.
"""

ROWS = 2
STRIDE = 128


class _Seq:
    seq_id = 0

    def __init__(self, seq_id, *, block_table, cached, scheduled, is_prefill=True):
        self.seq_id = seq_id
        self.block_table = block_table
        self.num_cached_tokens = cached
        self.num_scheduled_tokens = scheduled
        self.is_prefill = is_prefill
        self.is_finished = False

    def __len__(self):
        return self.num_cached_tokens + self.num_scheduled_tokens


def _runner():
    from mini_vllm.engine.model_runner import ModelRunner

    runner = ModelRunner.__new__(ModelRunner)
    # plan_kv_mirror bails out immediately when the mirror was never allocated, so
    # it must be non-None here; these cases never dereference it (the rebuild
    # fails on the empty block table before any gather, and the success case
    # starts at position 0, where no rebuild is needed).
    runner.kv_mirror = object()
    runner.mirror_stride = STRIDE
    runner.mirror_seqs = ROWS
    runner._mirror_plan = None
    runner._mirror_row_of = {}
    runner._mirror_row_seq = [None] * ROWS
    runner._mirror_filled = [0] * ROWS
    runner._mirror_last_use = [0] * ROWS
    runner._mirror_step = 0
    return runner


def _snapshot(runner):
    """The six bookkeeping fields a plan may touch, copied as they stand."""
    return {
        "_mirror_plan": runner._mirror_plan,
        "_mirror_row_of": dict(runner._mirror_row_of),
        "_mirror_row_seq": list(runner._mirror_row_seq),
        "_mirror_filled": list(runner._mirror_filled),
        "_mirror_last_use": list(runner._mirror_last_use),
        "_mirror_step": runner._mirror_step,
    }


def _released(before, runner):
    """Rows the entry state bound that the runner has legitimately given back.

    ``plan_kv_mirror`` releases a *finished* sequence's row (``:462``) before any
    of its bail-outs, so that one delta is the only difference a failed plan is
    allowed to show.  Everything else is staged in the shadow dicts and committed
    only at the end, which is the invariant these cases pin.
    """
    freed = set()
    for row, seq in enumerate(before["_mirror_row_seq"]):
        if seq is not None and seq.is_finished and runner._mirror_row_seq[row] is None:
            freed.add(row)
    return freed


def _expected_after_bail(before, freed):
    """What the runner must look like after a bail: entry state, plus releases."""
    row_of = dict(before["_mirror_row_of"])
    row_seq = list(before["_mirror_row_seq"])
    filled = list(before["_mirror_filled"])
    for row in freed:
        row_of.pop(row_seq[row].seq_id, None)
        row_seq[row] = None
        filled[row] = 0
    return {
        "_mirror_plan": None,
        "_mirror_row_of": row_of,
        "_mirror_row_seq": row_seq,
        "_mirror_filled": filled,
        "_mirror_last_use": list(before["_mirror_last_use"]),
        "_mirror_step": before["_mirror_step"],
    }


def _assert_bail_committed_nothing(runner, before, why):
    """A bail may clear ``_mirror_plan`` and release finished rows -- nothing else.

    This replaces a set of constants that described a *virgin* runner (``{}``,
    ``[None]*ROWS``, ``[0]*ROWS``, ``0``).  Those constants cannot express a
    dirty start: correct code that bails after an earlier plan committed leaves
    the committed row bound, and a rollback that wipes exactly those five fields
    to their virgin values satisfies every constant while destroying a live
    binding -- a false negative in the only test of the invariant.  Comparing
    against the entry state catches both directions.
    """
    freed = _released(before, runner)
    expected = _expected_after_bail(before, freed)
    moved = []
    for name, want in expected.items():
        got = getattr(runner, name)
        if got != want:
            moved.append(f"{name}: {want!r} -> {got!r}")
    assert not moved, (
        f"{why}; a bail moved {len(moved)} field(s) away from the entry state "
        f"(released rows {sorted(freed) if freed else 'none'}): " + "; ".join(moved)
    )


def test_a_row_that_cannot_be_rebuilt_commits_nothing():
    """The ``:472`` bail fires after the row was bound; it must roll that back."""
    runner = _runner()
    # start = 8 > 0 with no paged blocks: ``_rebuild_mirror_row`` returns False
    # only after the row has been taken, bound and marked unfilled.
    seq = _Seq(0, block_table=[], cached=8, scheduled=8)
    before = _snapshot(runner)

    runner.plan_kv_mirror([seq], is_prefill=True)

    _assert_bail_committed_nothing(
        runner,
        before,
        "a failed rebuild left the mirror rowbound to the sequence: "
        f"_mirror_row_of={runner._mirror_row_of}, row_seq={runner._mirror_row_seq}, "
        f"step={runner._mirror_step}",
    )


def test_a_failure_after_a_good_prefix_rolls_the_prefix_back():
    """Success then failure must not keep the successful prefix's bindings."""
    runner = _runner()
    good = _Seq(0, block_table=[], cached=0, scheduled=8)  # filled 0 == start, no rebuild
    bad = _Seq(1, block_table=[], cached=8, scheduled=8)  # rebuild impossible
    before = _snapshot(runner)

    runner.plan_kv_mirror([good, bad], is_prefill=True)

    _assert_bail_committed_nothing(
        runner,
        before,
        "the walked prefix survived a later failure: "
        f"_mirror_row_of={runner._mirror_row_of}, plan={runner._mirror_plan}",
    )


def test_a_bail_after_a_committed_plan_keeps_the_committed_state():
    """Dirty start: the entry state is not virgin, and the bail must keep it.

    The old constants could only describe a fresh runner, so this shape -- a
    plan that already committed a row, then a second call that bails -- was
    unrepresentable even though it is the normal case in a serving loop.
    """
    runner = _runner()
    kept = _Seq(0, block_table=[], cached=0, scheduled=8)
    runner.plan_kv_mirror([kept], is_prefill=True)
    assert runner._mirror_plan == {0: (0, 0, 8)}
    assert runner._mirror_filled == [8, 0]
    before = _snapshot(runner)

    # ``end = 129 > stride`` bails at the top of the walk, before any row is taken.
    too_long = _Seq(1, block_table=[], cached=0, scheduled=STRIDE + 1)
    runner.plan_kv_mirror([too_long], is_prefill=True)

    _assert_bail_committed_nothing(
        runner,
        before,
        "a bail over a committed plan discarded the live binding",
    )
    assert runner._mirror_row_of == {0: 0}, (
        f"the committed binding was dropped by a later bail: {runner._mirror_row_of}"
    )
    assert runner._mirror_row_seq[0] is kept, "the committed row was unbound by a later bail"
    assert runner._mirror_filled == [8, 0], (
        f"the committed filled length was rolled back by a later bail: {runner._mirror_filled}"
    )
    assert runner._mirror_step == 1, "the bail advanced the step counter"


def test_a_bail_releases_only_the_finished_owners_row():
    """Dirty start: one finished row is given back before the bail, and only it.

    ``_release_finished_mirror_rows`` runs before every bail-out, so a failed
    plan legitimately unbinds a finished sequence.  Every other field -- the
    surviving owner's binding, its filled length, the last-use stamps and the
    step counter -- has to come back exactly as it was found.
    """
    runner = _runner()
    done = _Seq(0, block_table=[], cached=0, scheduled=8)
    alive = _Seq(1, block_table=[], cached=0, scheduled=8)
    runner.plan_kv_mirror([done, alive], is_prefill=True)
    assert runner._mirror_row_of == {0: 0, 1: 1}
    before = _snapshot(runner)

    done.is_finished = True
    too_long = _Seq(2, block_table=[], cached=0, scheduled=STRIDE + 1)
    runner.plan_kv_mirror([too_long], is_prefill=True)

    _assert_bail_committed_nothing(
        runner,
        before,
        "a bail dropped a binding it was only allowed to drop for the finished owner",
    )
    assert runner._mirror_row_of == {1: 1}, (
        f"the finished owner's row was not the only binding dropped: {runner._mirror_row_of}"
    )
    assert runner._mirror_row_seq == [None, alive], (
        f"a live row lost its owner: {runner._mirror_row_seq}"
    )
    assert runner._mirror_filled == [0, 8], (
        f"a released row kept a filled length or the survivor lost one: {runner._mirror_filled}"
    )
    assert runner._mirror_last_use == before["_mirror_last_use"]
    assert runner._mirror_step == before["_mirror_step"]


def test_a_valid_plan_still_commits_every_field():
    """Regression half: the success path must still write all five fields."""
    runner = _runner()
    seqs = [
        _Seq(0, block_table=[], cached=0, scheduled=8),
        _Seq(1, block_table=[], cached=0, scheduled=8),
    ]

    runner.plan_kv_mirror(seqs, is_prefill=True)

    assert runner._mirror_plan == {0: (0, 0, 8), 1: (1, 0, 8)}
    assert runner._mirror_row_of == {0: 0, 1: 1}
    assert runner._mirror_row_seq == seqs
    assert runner._mirror_filled == [8, 8]
    assert runner._mirror_last_use == [1, 1]
    assert runner._mirror_step == 1


# --------------------------------------------------------------------------- #
# The bookkeeping can be atomic while the TENSOR write is not.
#
# Cycle 045120.  ``plan_kv_mirror`` rebuilds a row *inside* the reserve loop, so a
# sequence that fails after an earlier one was rebuilt leaves that row physically
# overwritten while the committed state still binds it to the previous owner.  The
# state is consistent; the data is not, and because ``filled[row] == start`` then
# suppresses the next mandatory rebuild, the owner reads another sequence's KV.
# --------------------------------------------------------------------------- #

BS = 8
NB = 8
LAYERS = 2
H = 1
D = 1
TROWS = 2
TSTRIDE = 32


def _tensor_runner():
    import torch

    from mini_vllm.engine.model_runner import ModelRunner

    runner = ModelRunner.__new__(ModelRunner)
    runner.block_size = BS
    runner.kv_cache = torch.zeros(2, LAYERS, NB, BS, H, D)
    runner.kv_mirror = torch.zeros(2, LAYERS, TROWS, TSTRIDE, H, D)
    runner.mirror_stride, runner.mirror_seqs = TSTRIDE, TROWS
    runner._mirror_plan = None
    runner._mirror_row_of = {}
    runner._mirror_row_seq = [None] * TROWS
    runner._mirror_filled = [0] * TROWS
    runner._mirror_last_use = [0] * TROWS
    runner._mirror_step = 0
    return runner


def _fill_paged(runner, seq, value):
    for pos in range(seq.num_cached_tokens):
        blk, off = seq.block_table[pos // BS], pos % BS
        runner.kv_cache[0, :, blk, off] = value
        runner.kv_cache[1, :, blk, off] = value


def _row_values(runner, row, length):
    return runner.kv_mirror[:, :, row, :length]


def _seed_two_rows(runner):
    """Two rows held by two absent sequences, X on row 0 (least recently used)."""
    import torch

    x = _Seq(0, block_table=[0, 1], cached=8, scheduled=8)
    y = _Seq(1, block_table=[2, 3], cached=8, scheduled=8)
    _fill_paged(runner, x, 7.0)
    _fill_paged(runner, y, 9.0)
    runner.plan_kv_mirror([x], is_prefill=True)
    runner.plan_kv_mirror([y], is_prefill=True)
    assert runner._mirror_row_of == {x.seq_id: 0, y.seq_id: 1}
    assert torch.equal(_row_values(runner, 0, 8), torch.full_like(_row_values(runner, 0, 8), 7.0))
    # Y is the more recently used row, so the next admission evicts X (row 0).
    runner._mirror_last_use = [1, 2]
    return x, y


def test_a_failed_step_must_not_overwrite_a_committed_row():
    """A rebuild followed by a bail-out must leave the mirror tensors untouched."""
    import torch

    runner = _tensor_runner()
    x, y = _seed_two_rows(runner)

    # B is rebuildable (start 8, real blocks) and evicts X's row; ``bad`` then asks
    # for more context than the window, so the loop bails after B was rebuilt.
    b = _Seq(2, block_table=[4, 5], cached=8, scheduled=8)
    _fill_paged(runner, b, 3.0)
    bad = _Seq(3, block_table=[6, 7], cached=40, scheduled=1)

    runner.plan_kv_mirror([b, bad], is_prefill=True)

    assert runner._mirror_plan is None
    assert runner._mirror_row_of == {x.seq_id: 0, y.seq_id: 1}
    assert runner._mirror_row_seq[0] is x
    assert runner._mirror_filled == [16, 16]
    row0 = _row_values(runner, 0, 8)
    assert torch.equal(row0, torch.full_like(row0, 7.0)), (
        "a failed step overwrote row 0 with the evictor's KV: the bookkeeping rolled "
        f"back but the tensor did not (row0[0,0,0,0,0]={row0[0, 0, 0, 0, 0].item()})"
    )


def test_the_owner_still_reads_its_own_kv_after_a_failed_step():
    """``filled[row] == start`` must not suppress the rebuild the row needs."""
    import torch

    runner = _tensor_runner()
    x, _y = _seed_two_rows(runner)

    b = _Seq(2, block_table=[4, 5], cached=8, scheduled=8)
    _fill_paged(runner, b, 3.0)
    bad = _Seq(3, block_table=[6, 7], cached=40, scheduled=1)
    runner.plan_kv_mirror([b, bad], is_prefill=True)

    # X comes back for one more token: start 16 == filled[0], so no rebuild runs.
    x.num_cached_tokens = 16
    x.num_scheduled_tokens = 1
    runner.plan_kv_mirror([x], is_prefill=True)

    assert runner._mirror_plan == {x.seq_id: (0, 16, 17)}
    row0 = _row_values(runner, 0, 8)
    assert torch.equal(row0, torch.full_like(row0, 7.0)), (
        "the mirror row no longer holds the owner's KV, so this step would attend "
        f"over another sequence's data (row0[0,0,0,0,0]={row0[0, 0, 0, 0, 0].item()})"
    )


# --------------------------------------------------------------------------- #
# Cycle 051002.  The two-pass split above made the rebuild pass "infallible" by
# copying ``_rebuild_mirror_row``'s only *refusal* into the reserve pass -- but
# that method does not refuse those cases, it **raises** on them: it delegates to
# ``_gather_cached``, which raises on an all-negative prefix, on an id outside the
# paged cache, and (via the assignment) on a table shorter than the prefix.  A
# raise in the rebuild pass is the 045120 corruption with a different door: the
# rows rebuilt before it are physically overwritten, the bookkeeping rolls back,
# and the committed owner then skips its own mandatory rebuild.
# --------------------------------------------------------------------------- #


def _assert_committed(cyc, x, y, row0_expected):
    import torch

    assert cyc._mirror_plan is None
    assert cyc._mirror_row_of == {x.seq_id: 0, y.seq_id: 1}
    assert cyc._mirror_row_seq == [x, y]
    assert cyc._mirror_filled == [16, 16]
    row0 = _row_values(cyc, 0, 8)
    assert torch.equal(row0, torch.full_like(row0, row0_expected)), (
        "a failed step overwrote row 0 with the evictor's KV: the bookkeeping rolled "
        f"back but the tensor did not (row0[0,0,0,0,0]={row0[0, 0, 0, 0, 0].item()})"
    )


def test_an_all_negative_prefix_bails_instead_of_raising():
    """``_gather_cached`` raises on an empty id list; the plan must bail first."""
    runner = _tensor_runner()
    x, y = _seed_two_rows(runner)

    # Z would take row 0 from X, and its first block is unallocated (-1).
    z = _Seq(2, block_table=[-1, -1], cached=8, scheduled=8)
    runner.plan_kv_mirror([z], is_prefill=True)

    _assert_committed(runner, x, y, 7.0)


def test_an_out_of_range_block_id_bails_instead_of_indexing():
    """``k_cache[ids]`` raises for an id past the last block; bail first."""
    runner = _tensor_runner()
    x, y = _seed_two_rows(runner)

    z = _Seq(2, block_table=[99, 98], cached=8, scheduled=8)
    runner.plan_kv_mirror([z], is_prefill=True)

    _assert_committed(runner, x, y, 7.0)


def test_a_block_table_shorter_than_the_prefix_bails_instead_of_mismatching():
    """A short table yields fewer gathered rows than ``start``; bail first."""
    runner = _tensor_runner()
    x, y = _seed_two_rows(runner)

    z = _Seq(2, block_table=[6], cached=16, scheduled=1)
    runner.plan_kv_mirror([z], is_prefill=True)

    _assert_committed(runner, x, y, 7.0)

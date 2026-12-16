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


def _assert_pristine(runner, why):
    assert runner._mirror_plan is None, why
    assert runner._mirror_row_of == {}, why
    assert runner._mirror_row_seq == [None] * ROWS, why
    assert runner._mirror_filled == [0] * ROWS, why
    assert runner._mirror_last_use == [0] * ROWS, why
    assert runner._mirror_step == 0, why


def test_a_row_that_cannot_be_rebuilt_commits_nothing():
    """The ``:472`` bail fires after the row was bound; it must roll that back."""
    runner = _runner()
    # start = 8 > 0 with no paged blocks: ``_rebuild_mirror_row`` returns False
    # only after the row has been taken, bound and marked unfilled.
    seq = _Seq(0, block_table=[], cached=8, scheduled=8)

    runner.plan_kv_mirror([seq], is_prefill=True)

    _assert_pristine(
        runner,
        "a failed rebuild left the mirror rowbound to the sequence: "
        f"_mirror_row_of={runner._mirror_row_of}, row_seq={runner._mirror_row_seq}, "
        f"step={runner._mirror_step}",
    )


def test_a_failure_after_a_good_prefix_rolls_the_prefix_back():
    """Success then failure must not keep the successful prefix's bindings."""
    runner = _runner()
    good = _Seq(0, block_table=[], cached=0, scheduled=8)  # filled 0 == start, no rebuild
    bad = _Seq(1, block_table=[], cached=8, scheduled=8)  # rebuild impossible

    runner.plan_kv_mirror([good, bad], is_prefill=True)

    _assert_pristine(
        runner,
        "the walked prefix survived a later failure: "
        f"_mirror_row_of={runner._mirror_row_of}, plan={runner._mirror_plan}",
    )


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

"""A pickled ``Sequence`` must arrive with the two attributes only ``__init__`` writes.

``__setstate__`` never runs ``__init__``, so anything the constructor assigns that
is not on the wire is simply absent on the far side.  ``seq_id`` and ``status``
(``sequence.py:48-49``) were exactly that, and rank>0 reads both off the
*unpickled* object before any tensor work:

* ``ModelRunner.plan_kv_mirror`` opens with
  ``current = {seq.seq_id: seq for seq in seqs}`` (``model_runner.py:495``) and
  ``_take_mirror_row`` pops ``evicted.seq_id`` -- so the first eager step of a TP
  worker raised ``AttributeError: 'Sequence' object has no attribute 'seq_id'``.
* ``_release_finished_mirror_rows`` asks ``seq.is_finished``
  (``model_runner.py:395``), which is ``self.status == FINISHED``
  (``sequence.py:80-81``) -- a row bound on step 1 still holds a far-side object,
  so step 2 raised on ``status``.  Transporting only ``seq_id`` would have moved
  the crash one step later.

The identity travels as fields 9 and 10 (fields 1-8 keep their positions), and a
payload from an older build gets a locally minted id plus ``WAITING``: a kept row
is re-validated by ``filled[row] != start`` before it is read, while a wrong
``FINISHED`` would free a row under a live owner.
"""

import pickle

import pytest

from mini_vllm.engine.sequence import Sequence, SequenceStatus


@pytest.fixture(autouse=True)
def _restore_published_geometry():
    original = Sequence.block_size
    yield
    Sequence.set_block_size(original)


def _admit(token_ids, block_size=4):
    Sequence.set_block_size(block_size)
    return Sequence(list(token_ids))


def test_the_transported_sequence_keeps_its_identity():
    seq = _admit(range(5))
    seq.status = SequenceStatus.RUNNING

    transported = pickle.loads(pickle.dumps(seq))

    assert transported.seq_id == seq.seq_id
    assert transported.status is SequenceStatus.RUNNING
    # The exact expressions that raised before this cycle.
    assert {transported.seq_id: transported}[seq.seq_id] is transported
    assert transported.is_finished is False


def test_a_transported_finished_sequence_still_reports_finished():
    seq = _admit(range(5))
    seq.status = SequenceStatus.FINISHED

    transported = pickle.loads(pickle.dumps(seq))

    # ``_release_finished_mirror_rows`` frees the row on this answer.
    assert transported.status is SequenceStatus.FINISHED
    assert transported.is_finished is True


def test_a_transported_batch_has_distinct_ids_so_the_mirror_can_key_rows():
    batch = [_admit(range(3)), _admit(range(3))]
    batch[1].status = SequenceStatus.RUNNING

    far_side = pickle.loads(pickle.dumps(batch))
    current = {seq.seq_id: seq for seq in far_side}

    assert len(current) == 2
    assert [seq.seq_id for seq in far_side] == [seq.seq_id for seq in batch]


def test_a_second_round_trip_is_stable_and_mints_no_new_identity():
    seq = _admit(range(5))
    seq.status = SequenceStatus.RUNNING
    seq.is_prefill = False
    seq.append_token(5)

    once = pickle.loads(pickle.dumps(seq))
    again = pickle.loads(pickle.dumps(once))

    assert (again.seq_id, again.status) == (seq.seq_id, SequenceStatus.RUNNING)
    assert again.is_prefill is False
    assert again.num_tokens == 6
    assert again.last_token == 5


def test_a_payload_from_before_identity_was_transported_still_unpickles():
    seq = _admit(range(5))
    # The eight-field tuple shipped before this cycle: geometry, no identity.
    legacy = (
        seq.num_tokens,
        seq.num_prompt_tokens,
        seq.num_cached_tokens,
        seq.num_scheduled_tokens,
        seq.block_table,
        list(seq.token_ids),
        seq.block_size,
        seq.is_prefill,
    )

    restored = Sequence.__new__(Sequence)
    restored.__setstate__(legacy)

    assert restored.block_size == 4
    assert restored.is_prefill is True
    assert restored.token_ids == [0, 1, 2, 3, 4]
    # Minted locally, and deliberately *not* finished: a wrong FINISHED would
    # hand a live mirror row to the eviction path.
    assert isinstance(restored.seq_id, int)
    assert restored.status is SequenceStatus.WAITING
    assert restored.is_finished is False

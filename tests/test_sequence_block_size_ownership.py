"""A live Sequence keeps the KV block geometry it was admitted under.

``Sequence.block_size`` is process-global class state, published by
``LLMEngine.__init__`` and ``ModelRunner.__init__``.  Reading it through the
class at every property access means the geometry of an *already admitted*
sequence can be rewritten from outside: a second engine -- or a same-process
reconfigure -- publishing a different block size changes ``num_blocks``,
``last_block_num_tokens`` and ``block(i)`` for a sequence the scheduler is
already holding.  ``block(i)`` is the token list fed to ``compute_hash`` and to
the block manager's content check, so the consequences are silent prefix-cache
aliasing plus an unindexable block-table tail, not a cosmetic mismatch.

These tests are model-free: they exercise the real ``Sequence`` geometry.
"""

import pytest

from mini_vllm.engine.sequence import Sequence


@pytest.fixture(autouse=True)
def _restore_published_block_size():
    """Keep this module's class-state changes from leaking into other tests."""
    original = Sequence.block_size
    try:
        yield
    finally:
        Sequence.set_block_size(original)


def test_a_second_engine_cannot_re_decompose_a_live_sequence():
    Sequence.set_block_size(4)
    seq = Sequence([1, 2, 3, 4, 5])
    assert seq.num_blocks == 2
    assert seq.last_block_num_tokens == 1

    # Another engine starts in this process and publishes its own geometry.
    Sequence.set_block_size(8)

    # The live sequence keeps the geometry it was admitted under.
    assert seq.num_blocks == 2
    assert seq.last_block_num_tokens == 1


def test_the_prefix_hash_input_does_not_move_under_a_live_sequence():
    Sequence.set_block_size(4)
    seq = Sequence([1, 2, 3, 4, 5])
    admitted = [seq.block(i) for i in range(seq.num_blocks)]
    assert admitted == [[1, 2, 3, 4], [5]]

    Sequence.set_block_size(8)

    # ``block(0)`` is what compute_hash() hashes and what the block manager
    # compares when it decides two blocks hold the same content.
    assert [seq.block(i) for i in range(seq.num_blocks)] == admitted


def test_every_block_of_a_live_sequence_stays_indexable():
    Sequence.set_block_size(4)
    seq = Sequence([1, 2, 3, 4, 5])
    seq.block_table = [0, 1]

    Sequence.set_block_size(8)

    # block() asserts 0 <= i < num_blocks.  A shrunk num_blocks makes the tail
    # of the block table unreachable, which is what makes hash_blocks() trip.
    assert [seq.block(i) for i in range(len(seq.block_table))] == [[1, 2, 3, 4], [5]]


def test_new_sequences_adopt_the_published_geometry():
    # Control: publication must still take effect for requests admitted after it.
    Sequence.set_block_size(4)
    assert Sequence([1, 2, 3, 4, 5]).num_blocks == 2
    Sequence.set_block_size(8)
    assert Sequence([1, 2, 3, 4, 5]).num_blocks == 1


def test_the_class_attribute_still_reports_the_last_published_value():
    # check_block_size_agrees() and the TP-worker guard read the class attribute,
    # so publication must stay observable there even though instances pin theirs.
    Sequence.set_block_size(4)
    seq = Sequence([1, 2, 3, 4, 5])
    Sequence.set_block_size(32)
    assert Sequence.block_size == 32
    assert seq.block_size == 4

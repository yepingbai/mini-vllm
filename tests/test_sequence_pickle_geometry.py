"""A pickled ``Sequence`` must arrive with the geometry it was admitted under.

``Sequence.__getstate__`` is the tensor-parallel transport: ``ModelRunner``
pickles every sequence on every step once ``world_size > 1``
(``model_runner.py`` ``_broadcast`` / ``_receive``) and the worker's
``prepare_decode`` then reads ``seq.num_blocks`` / ``seq.block(i)`` -- the token
lists that are hashed into the prefix cache -- from the *unpickled* object.

Cycle 162001 made the KV block geometry per-instance (``Sequence.block_size`` is
captured in ``__init__``), but the tuple carried no ``block_size`` and
``__setstate__`` never runs ``__init__``, so an unpickled sequence silently fell
back to the process-global class value: the pre-162001 behaviour, restored on the
one path that decomposes a *live* request.  ``is_prefill`` was likewise derived
from ``isinstance(last_state, list)`` rather than transported, so a decode-state
sequence had no ``is_prefill`` at all and raised ``AttributeError`` on the next
pickle.
"""

import pickle

import pytest

from mini_vllm.engine.sequence import Sequence


@pytest.fixture(autouse=True)
def _restore_published_geometry():
    """Every test here publishes geometry; leave the process as it was found."""
    original = Sequence.block_size
    yield
    Sequence.set_block_size(original)


def _admit(token_ids, block_size, **kwargs):
    Sequence.set_block_size(block_size)
    return Sequence(list(token_ids), **kwargs)


def test_the_unpickled_sequence_keeps_its_admitted_decomposition():
    seq = _admit(range(9), 4)  # 9 tokens -> 3 blocks at bs=4
    assert (seq.num_blocks, seq.last_block_num_tokens) == (3, 1)

    transported = pickle.loads(pickle.dumps(seq))
    # A second engine publishes a different geometry in the same process: the
    # transported request must not follow it.
    Sequence.set_block_size(8)

    assert transported.block_size == 4
    assert transported.num_blocks == 3
    assert transported.last_block_num_tokens == 1
    assert transported.block(0) == [0, 1, 2, 3]
    assert transported.block(2) == [8]


def test_the_hash_input_is_identical_on_the_far_side_of_the_transport():
    seq = _admit(range(9), 4)
    seq.block_table = [0, 1, 2]
    before = [seq.block(i) for i in range(seq.num_blocks)]

    transported = pickle.loads(pickle.dumps(seq))
    Sequence.set_block_size(8)
    after = [transported.block(i) for i in range(transported.num_blocks)]

    assert after == before
    # ... and every block-table entry stays addressable: block() asserts
    # 0 <= i < num_blocks, which is exactly how BlockManager.hash_blocks fails.
    assert transported.block_table == [0, 1, 2]
    for entry in transported.block_table:
        assert transported.block(entry) in before


def test_a_decode_state_sequence_survives_a_second_round_trip():
    seq = _admit(range(5), 4)
    seq.is_prefill = False
    seq.append_token(5)

    transported = pickle.loads(pickle.dumps(seq))
    assert transported.is_prefill is False
    # The far side of a later step re-pickles what it received.
    again = pickle.loads(pickle.dumps(transported))
    assert again.is_prefill is False
    assert again.num_tokens == 6
    assert again.last_token == 5


def test_a_prefill_state_sequence_keeps_its_token_list_and_flag():
    seq = _admit(range(5), 4)
    transported = pickle.loads(pickle.dumps(seq))
    assert transported.is_prefill is True
    assert transported.token_ids == [0, 1, 2, 3, 4]


def test_a_pre_163002_payload_still_unpickles_and_adopts_the_published_geometry():
    # Compatibility control: the six-field tuple used before this cycle carries
    # no geometry, so it must keep working and take the published value.
    seq = _admit(range(5), 4)
    legacy = (
        seq.num_tokens,
        seq.num_prompt_tokens,
        seq.num_cached_tokens,
        seq.num_scheduled_tokens,
        seq.block_table,
        list(seq.token_ids),
    )
    restored = Sequence.__new__(Sequence)
    restored.__setstate__(legacy)
    assert restored.block_size == 4
    assert restored.is_prefill is True
    assert restored.token_ids == [0, 1, 2, 3, 4]

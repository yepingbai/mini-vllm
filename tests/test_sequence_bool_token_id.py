"""A prompt token id must be an integer, and ``bool`` is not an integer here.

``Sequence.__init__`` has refused non-``Integral`` prompt token ids since the
guard was introduced (sequence.py:41-46), with a comment that names the exact
harm: a fractional id is silently truncated by ``torch.tensor(..., dtype=int64)``
and the engine then serves a prompt the caller never sent.  ``bool`` is a
subclass of ``int`` in Python, so ``isinstance(True, numbers.Integral)`` is True
and the guard lets it through: ``add_request([True, 5, False, 6])`` is admitted
and embedded as ``[1, 5, 0, 6]``.  ``False`` is also token id 0, so a prompt
built from a stray boolean (``[tok > 0 for tok in ids]``) silently decodes to
text nobody asked for.

``SamplingParams`` already refuses booleans for every field it validates
(sampling_params.py:68), so a boolean token id is the one integer-shaped hole
left in the same request.  These tests pin the refusal, and pin that the fix
does not over-reach: real integers, ``IntEnum`` members and ``numpy`` scalars
are still integers and must still be admitted.
"""

import ast
import enum
import numbers
import pathlib

import pytest

from mini_vllm.engine.sequence import Sequence

REPO = pathlib.Path(__file__).resolve().parents[1]
SEQUENCE_PY = REPO / "mini_vllm" / "engine" / "sequence.py"

BOOLEAN_PROMPTS = [
    [True, 5, False, 6],
    [True],
    [False],
    [7, 8, 9, True],
    [7, 8, 9, False],
]


def test_bool_prompt_token_id_is_refused():
    """The acceptance test: red on the unpatched tree, which admits the prompt."""
    with pytest.raises(ValueError, match="bool"):
        Sequence([True, 5, False, 6])


@pytest.mark.parametrize("prompt", BOOLEAN_PROMPTS)
def test_bool_is_refused_at_every_position(prompt):
    """``True`` and ``False`` are both wrong, and position must not matter."""
    with pytest.raises(ValueError):
        Sequence(list(prompt))


def test_the_error_message_names_the_type_and_the_value():
    """A caller has to be able to tell which token and which type was refused."""
    with pytest.raises(ValueError) as excinfo:
        Sequence([7, 8, True])
    message = str(excinfo.value)
    assert "bool" in message, message
    assert "True" in message, message


def test_the_refusal_keeps_the_non_integer_wording():
    """The bool branch must not replace the guard's existing message shape."""
    with pytest.raises(ValueError, match="is not an integer"):
        Sequence([True, 5])


def test_a_float_is_still_refused():
    """The guard's original case must keep working (this is the pre-existing half)."""
    with pytest.raises(ValueError, match="float"):
        Sequence([7.5, 8])


def test_real_integers_are_still_admitted():
    """No over-reach: the fix must not touch the integer path."""
    seq = Sequence([1, 5, 0, 6])
    assert seq.token_ids == [1, 5, 0, 6]
    assert seq.num_prompt_tokens == 4
    assert seq.last_token == 6


def test_int_subclasses_are_still_admitted():
    """``numbers.Integral`` is the contract; ``bool`` is the single exception."""

    class TokenId(enum.IntEnum):
        A = 42
        B = 43

    class MyInt(int):
        pass

    seq = Sequence([TokenId.A, MyInt(43)])
    assert seq.token_ids == [42, 43]
    assert all(isinstance(t, int) for t in seq.token_ids)


def test_numpy_integers_are_still_admitted():
    """``numpy`` scalars are ``Integral``; refusing them would break callers."""
    numpy = pytest.importorskip("numpy")
    assert isinstance(numpy.int64(7), numbers.Integral)
    seq = Sequence([numpy.int64(7), numpy.int32(8)])
    assert seq.token_ids == [7, 8]


def test_the_guard_still_rejects_a_non_iterable_token_list():
    """Unrelated shape errors keep their own error, not the token-id guard."""
    with pytest.raises(TypeError):
        Sequence(7)


def test_the_guard_is_a_bool_aware_integral_check():
    """Structural pin: the guard must mention ``bool`` and still use ``Integral``.

    This is intentionally a source check rather than a timing check -- it fails
    on the unpatched tree for the same reason the behavioural tests do, and it
    stops a later "simplification" back to a bare ``isinstance(Integral)``.
    """
    tree = ast.parse(SEQUENCE_PY.read_text())
    guards = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.If) and "isinstance" in ast.unparse(node.test)
    ]
    assert guards, "no isinstance guard found in sequence.py"
    mentions_bool = [node for node in guards if "bool" in ast.unparse(node.test)]
    assert mentions_bool, (
        "no isinstance guard in sequence.py mentions bool; the bool hole is open again"
    )
    combined = " ".join(ast.unparse(node.test) for node in mentions_bool)
    assert "Integral" in combined, combined

"""The embedding source table must have exactly the declared number of rows.

``VocabParallelEmbedding.weight_loader`` copies a *shard* out of the checkpoint
table::

    shard_size = param.data.size(0)          # num_embeddings // tp_size
    param.data.copy_(loaded_weight.narrow(0, tp_rank * shard_size, shard_size))

``narrow`` truncates instead of complaining, so the row count of the source was
never checked.  With ``config.vocab_size = 16`` against a checkpoint whose
``model.embed_tokens.weight`` (and tied ``lm_head``) has 32 rows, the loader
kept the first 16 rows, logged nothing and returned OK -- and the engine then
served a model in which token ids 16..31 are unaddressable, while every
geometry check in ``utils/loader.py`` (GQA heads, head_dim, intermediate_size,
extra layers, tied aliases) still passed because none of them looks at the
vocabulary axis.  The short direction is just as silent in the opposite order:
a 16-row table against ``vocab_size = 32`` only failed later, inside
``narrow``, with a shape complaint that names neither the vocabulary nor the
config.

The rule the loader can actually enforce is exact agreement: the table's rows
must equal ``num_embeddings`` (times the tp size is *not* a factor -- the
checkpoint holds the full table on every rank).  These tests pin the refusal,
the message, and the two directions that must keep working, including the
tp>1 shard that a naive ``rows == param.data.size(0)`` check would reject.
"""

import pytest
import torch

from mini_vllm.layers.embed_head import ParallelLMHead, VocabParallelEmbedding
from mini_vllm.utils.parallel import init_parallel_state


@pytest.fixture(autouse=True)
def single_rank():
    init_parallel_state(0, 1)
    try:
        yield
    finally:
        init_parallel_state(0, 1)


def test_a_longer_table_is_refused_instead_of_truncated():
    # The l195117 case: config says 16, the checkpoint carries 32 rows.
    embedding = VocabParallelEmbedding(num_embeddings=16, embedding_dim=8)
    loaded = torch.arange(32 * 8, dtype=torch.float32).reshape(32, 8)
    # ``torch.empty`` leaves NaN garbage behind, and ``torch.equal`` is False for
    # NaN even against itself, so seed a known value instead of comparing to a
    # clone (a clone comparison passed alone and failed under the full suite).
    with torch.no_grad():
        embedding.weight.data.zero_()

    with pytest.raises(ValueError, match=r"32 rows.*num_embeddings=16|num_embeddings=16.*32 rows"):
        embedding.weight_loader(embedding.weight, loaded)
    # Nothing was copied: a refused load must not leave half a table behind.
    assert torch.count_nonzero(embedding.weight.data) == 0


def test_a_shorter_table_is_refused_with_a_vocabulary_message():
    embedding = VocabParallelEmbedding(num_embeddings=32, embedding_dim=8)
    loaded = torch.zeros(16, 8)

    with pytest.raises(ValueError, match=r"num_embeddings=32"):
        embedding.weight_loader(embedding.weight, loaded)


def test_an_exact_table_still_copies_verbatim():
    embedding = VocabParallelEmbedding(num_embeddings=32, embedding_dim=8)
    loaded = torch.arange(32 * 8, dtype=torch.float32).reshape(32, 8)
    embedding.weight_loader(embedding.weight, loaded)
    assert torch.equal(embedding.weight.data, loaded)


def test_the_lm_head_takes_the_same_guard():
    head = ParallelLMHead(num_embeddings=16, embedding_dim=8)
    with pytest.raises(ValueError, match=r"num_embeddings=16"):
        head.weight_loader(head.weight, torch.zeros(32, 8))


def test_a_full_table_is_accepted_at_tp_two():
    # Each rank loads the FULL table and narrows its own shard out of it, so the
    # guard must compare against the whole vocabulary, not the partition.
    init_parallel_state(1, 2)
    embedding = VocabParallelEmbedding(num_embeddings=32, embedding_dim=8)
    assert embedding.weight.data.size(0) == 16
    loaded = torch.arange(32 * 8, dtype=torch.float32).reshape(32, 8)

    embedding.weight_loader(embedding.weight, loaded)
    assert torch.equal(embedding.weight.data, loaded[16:32])

    with pytest.raises(ValueError, match=r"24 rows"):
        embedding.weight_loader(embedding.weight, torch.zeros(24, 8))

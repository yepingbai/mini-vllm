"""RED-FIRST: a temperature>0 draw must stay inside the model's addressable vocab."""
import torch
from mini_vllm.layers.sampler import Sampler

BOUND = 6          # token_id_upper_bound(vocab_size=10, tokenizer) -> 6
VOCAB = 10         # lm_head rows the sampler actually sees


def _logits():
    row = torch.full((1, VOCAB), -10.0)
    row[0, 9] = 10.0   # argmax is outside the addressable vocabulary
    return row


def test_temperature_path_respects_vocab_bound():
    tok = Sampler()(_logits(), torch.tensor([0.7]), torch.tensor([-1]),
                    torch.tensor([1.0]), vocab_size=BOUND)
    assert int(tok) < BOUND, f"drew {int(tok)} outside [0, {BOUND})"


def test_top_k_one_at_temperature_also_respects_bound():
    tok = Sampler()(_logits(), torch.tensor([0.7]), torch.tensor([1]),
                    torch.tensor([1.0]), vocab_size=BOUND)
    assert int(tok) < BOUND, f"top_k=1 drew {int(tok)} outside [0, {BOUND})"


def test_greedy_path_is_untouched():
    # temperature==0 returns the argmax before any vocab clip: byte-identical.
    tok = Sampler()(_logits(), torch.tensor([0.0]), torch.tensor([-1]),
                    torch.tensor([1.0]), vocab_size=BOUND)
    assert int(tok) == 9

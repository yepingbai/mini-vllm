"""Llama-family decoder models (Llama / Qwen2 / Mistral).

These architectures share Qwen3's layer layout; the only difference that matters
here is that Qwen3 normalises q/k per head (qk-norm) and Llama/Qwen2 do not.
Importing this module registers them, so a plain Llama checkpoint can be served
with the same engine.
"""

from mini_vllm.models.qwen3 import Qwen3ForCausalLM


class LlamaForCausalLM(Qwen3ForCausalLM):
    use_qk_norm = False


class Qwen2ForCausalLM(LlamaForCausalLM):
    pass


class MistralForCausalLM(LlamaForCausalLM):
    pass


__all__ = ["LlamaForCausalLM", "Qwen2ForCausalLM", "MistralForCausalLM"]

"""Model registry: maps ``hf_config.architectures`` to an implementation.

Adding a model means writing a module in this package and registering it here;
the engine, the scheduler and the API server stay untouched.
"""

from mini_vllm.models.llama import LlamaForCausalLM, MistralForCausalLM, Qwen2ForCausalLM
from mini_vllm.models.qwen3 import Qwen3ForCausalLM

MODEL_REGISTRY = {
    "Qwen3ForCausalLM": Qwen3ForCausalLM,
    "LlamaForCausalLM": LlamaForCausalLM,
    "Qwen2ForCausalLM": Qwen2ForCausalLM,
    "MistralForCausalLM": MistralForCausalLM,
}


def get_model_class(hf_config):
    architectures = getattr(hf_config, "architectures", None) or []
    for arch in architectures:
        if arch in MODEL_REGISTRY:
            return MODEL_REGISTRY[arch]
    raise ValueError(
        f"unsupported architecture(s) {architectures!r}; supported: {sorted(MODEL_REGISTRY)}"
    )

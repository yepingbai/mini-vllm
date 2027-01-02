"""An unknown ``LLMEngine`` keyword must fail loudly, not be dropped.

``LLMEngine.__init__`` used to funnel ``**kwargs`` through a ``Config`` field
allow-list -- ``mini_vllm/engine/llm_engine.py`` built
``{field.name for field in fields(Config)}`` and kept only the keys in it.  Any
misspelled keyword was therefore discarded before it reached the dataclass, so
``LLMEngine(model, max_model_lne=4096)`` ran the engine on
``Config.max_model_len = None`` (auto-sized from the model) without raising,
and the caller's limit silently did not apply.  ``Config`` is a
``@dataclass(slots=True)`` whose generated ``__init__`` already refuses
unknown keywords with ``TypeError: ... got an unexpected keyword argument
'<name>'``, so the filter converted a hard error into a wrong-but-green run.

These tests are model-free: an unknown keyword is rejected at the ``Config``
call itself, before ``__post_init__`` touches the filesystem and long before
``AutoTokenizer.from_pretrained`` runs, so nothing here needs weights.
"""

from __future__ import annotations

import ast
from dataclasses import fields
from pathlib import Path

import pytest

from mini_vllm.config import Config
from mini_vllm.engine.llm_engine import LLMEngine

ROOT = Path(__file__).resolve().parent.parent
LLM_ENGINE = ROOT / "mini_vllm" / "engine" / "llm_engine.py"

#: ``trace`` is an explicit parameter of ``LLMEngine.__init__``, not a
#: ``Config`` field, and every other keyword must name a real field.
NON_CONFIG_KEYWORDS = {"trace"}

#: Shipped trees whose ``LLMEngine(...)`` call sites are read by these tests.
#: ``benchmarks/results/gates/**`` holds archived probe scripts that no test
#: or gate executes, so they are not part of the contract.
CENSUS_ROOTS = ("mini_vllm", "benchmarks", "scripts", "tests")


def _config_fields() -> set[str]:
    return {field.name for field in fields(Config)}


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(), filename=str(path))


def _llm_engine_init() -> ast.FunctionDef:
    for node in ast.walk(_parse(LLM_ENGINE)):
        if isinstance(node, ast.FunctionDef) and node.name == "__init__":
            if any(arg.arg == "model" for arg in node.args.args):
                return node
    raise AssertionError("mini_vllm/engine/llm_engine.py no longer defines LLMEngine.__init__")


def _census_sites() -> list[tuple[Path, ast.Call]]:
    sites: list[tuple[Path, ast.Call]] = []
    for root_name in CENSUS_ROOTS:
        root = ROOT / root_name
        if not root.is_dir():
            continue
        for path in root.rglob("*.py"):
            if "results" in path.parts and "gates" in path.parts:
                continue
            if path.resolve() == Path(__file__).resolve():  # this file spells the typo on purpose
                continue
            try:
                tree = _parse(path)
            except SyntaxError:  # pragma: no cover - defensive
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
                if name == "LLMEngine":
                    sites.append((path, node))
    return sites


def test_unknown_keyword_raises_typeerror_naming_the_keyword():
    """The typo that motivated this fix must now surface as a ``TypeError``."""
    with pytest.raises(TypeError, match="max_model_lne"):
        LLMEngine("tiny-model", max_model_lne=4096)


def test_unknown_keyword_is_rejected_before_any_filesystem_access():
    """``Config.__init__`` raises at the call, so ``__post_init__`` never runs.

    A known keyword on the same non-existent path must instead reach
    ``__post_init__`` and fail its ``model`` directory check, which proves the
    ``TypeError`` above is the argument binding and not a later error.
    """
    with pytest.raises(ValueError, match="model must be a local directory"):
        LLMEngine("tiny-model", max_num_seqs=4)
    with pytest.raises(ValueError, match="model must be a local directory"):
        LLMEngine("tiny-model", trace=None)


def test_init_has_no_config_field_allow_list():
    """No filter may reappear between ``**kwargs`` and ``Config``."""
    source = LLM_ENGINE.read_text()
    assert "config_fields" not in source, (
        "llm_engine.py reintroduced a Config field allow-list; unknown keywords "
        "would be dropped silently instead of raising TypeError"
    )
    init = _llm_engine_init()
    config_calls = [
        node
        for node in ast.walk(init)
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "Config"
    ]
    assert len(config_calls) == 1, f"expected one Config(...) in __init__, found {len(config_calls)}"
    keywords = config_calls[0].keywords
    assert len(keywords) == 1 and keywords[0].arg is None, (
        "Config(...) must receive **kwargs directly, got "
        f"{[kw.arg for kw in keywords]}"
    )


def test_every_shipped_call_site_only_passes_config_fields():
    """The allow-list is only removable while no caller depends on it."""
    fields_ = _config_fields()
    allowed = fields_ | NON_CONFIG_KEYWORDS
    sites = _census_sites()
    # HEAD census: 8 direct ``LLMEngine(...)`` constructor sites in the shipped
    # trees above.  ``AsyncLLMEngine(...)`` wrappers forward a ``**mapping`` and
    # cannot be checked statically, so they are deliberately out of scope.
    assert len(sites) >= 8, f"LLMEngine(...) call-site census collapsed to {len(sites)} sites"
    offenders = []
    for path, call in sites:
        for keyword in call.keywords:
            if keyword.arg is None:  # **mapping, checked by the tests that build it
                continue
            if keyword.arg not in allowed:
                offenders.append(f"{path.relative_to(ROOT)}:{call.lineno} -> {keyword.arg}")
    assert not offenders, "unknown LLMEngine keyword(s) at shipped call sites:\n" + "\n".join(offenders)


def test_config_field_set_is_the_dataclass_contract():
    """Guard the census above against a silently widened ``Config``."""
    assert "model" in _config_fields()
    assert "max_model_len" in _config_fields()
    assert "max_model_lne" not in _config_fields()

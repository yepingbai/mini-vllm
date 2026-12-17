"""A fake Config must supply every attribute the constructor it is passed to reads.

``tests/test_seq_block_size.py`` builds its Config stand-in as a
``types.SimpleNamespace`` so the block-size bookkeeping can be pinned without a
checkpoint.  Commit 3f6e9156 then added a required ``config.vocab_size`` read to
``ModelRunner.__init__`` and left the stand-in alone, so all six tests in that
file died at construction -- for five recorded rounds, because every recorded
gate suite is a hand-picked subset and none of them selected the file.  The
whole tree was red in 0.27 s and nothing noticed.

This test is the tripwire for that class: parse ``ModelRunner.__init__`` for the
attributes it reads off its ``config`` parameter, find every fake Config in
``tests/`` that is handed to ``ModelRunner(...)``, and assert the fake provides
all of them.  It is deliberately scoped to the *consumer*: a repo-wide rule
("every fake config satisfies every ModelRunner read") would fail on
``tests/test_scheduler.py``'s ``make_config()``, which is a Scheduler stand-in
that is never passed to a ModelRunner and provides none of its attributes.

The census is static (``ast`` over the sources) rather than an import, so it
cannot be defeated by a factory that needs arguments, and so the fixture it
polices is read rather than trusted.
"""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RUNNER = ROOT / "mini_vllm" / "engine" / "model_runner.py"
TESTS = ROOT / "tests"

#: The attributes the constructor of interest must be able to read off a config
#: for the check below to be meaningful; if the parser stops finding these the
#: census itself broke, which is a failure, not a pass.
_REQUIRED_READS = {"model", "device", "hf_config", "kvcache_block_size", "vocab_size"}


def _init_config_reads():
    """The attribute names ``ModelRunner.__init__`` reads off ``config``."""
    tree = ast.parse(RUNNER.read_text(encoding="utf-8"))
    reads = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.ClassDef) and node.name == "ModelRunner"):
            continue
        for item in node.body:
            if not (isinstance(item, ast.FunctionDef) and item.name == "__init__"):
                continue
            for sub in ast.walk(item):
                if not isinstance(sub, ast.Attribute):
                    continue
                value = sub.value
                # config.<attr>
                if isinstance(value, ast.Name) and value.id == "config":
                    reads.add(sub.attr)
                # self.config.<attr>
                if (
                    isinstance(value, ast.Attribute)
                    and value.attr == "config"
                    and isinstance(value.value, ast.Name)
                    and value.value.id == "self"
                ):
                    reads.add(sub.attr)
    return reads


def _module_factories(tree):
    """``{factory name: keyword set or None}`` for every SimpleNamespace factory.

    ``None`` marks a factory that forwards ``**kwargs`` (``tests/test_scheduler.py``
    builds its fake that way), whose attribute set is not a literal of the source.
    """
    factories = {}
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        for sub in ast.walk(node):
            if not isinstance(sub, ast.Call):
                continue
            func = sub.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
            if name != "SimpleNamespace":
                continue
            if any(kw.arg is None for kw in sub.keywords):
                factories[node.name] = None
            else:
                factories[node.name] = {kw.arg for kw in sub.keywords}
            break
    return factories


def _runner_consumed_factories(tree, factories):
    """The factories of this module that are actually passed to ``ModelRunner``."""
    consumed = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
            continue
        if node.func.id != "ModelRunner" or not node.args:
            continue
        arg = node.args[0]
        # ModelRunner(_stub_config(...), ...)
        if isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name):
            if arg.func.id in factories:
                consumed.add(arg.func.id)
        # cfg = _stub_config(...); ModelRunner(cfg, ...)
        elif isinstance(arg, ast.Name):
            for sub in ast.walk(tree):
                if (
                    isinstance(sub, ast.Assign)
                    and isinstance(sub.value, ast.Call)
                    and isinstance(sub.value.func, ast.Name)
                    and sub.value.func.id in factories
                    and any(
                        isinstance(t, ast.Name) and t.id == arg.id for t in sub.targets
                    )
                ):
                    consumed.add(sub.value.func.id)
    return consumed


def fake_configs():
    """``[(file name, factory name, keyword set)]`` for fakes handed to ModelRunner."""
    found = []
    for path in sorted(TESTS.glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        factories = _module_factories(tree)
        for name in sorted(_runner_consumed_factories(tree, factories)):
            found.append((path.name, name, factories[name]))
    return found


def test_the_constructor_census_finds_the_reads_it_polices():
    reads = _init_config_reads()
    assert _REQUIRED_READS <= reads, sorted(_REQUIRED_READS - reads)


def test_the_seq_block_size_stub_is_enrolled():
    enrolled = {(name, factory) for name, factory, _ in fake_configs()}
    assert ("test_seq_block_size.py", "_stub_config") in enrolled


def test_the_scheduler_fake_is_not_enrolled():
    # It is a Scheduler stand-in, never passed to a ModelRunner; enrolling it
    # would be the false positive this census is scoped to avoid.
    assert "make_config" not in {factory for _, factory, _ in fake_configs()}


@pytest.mark.parametrize("file_name,factory,keywords", fake_configs())
def test_a_fake_config_supplies_every_attribute_its_constructor_reads(
    file_name, factory, keywords
):
    reads = _init_config_reads()
    assert keywords is not None, (
        f"tests/{file_name}::{factory} forwards **kwargs, so the attribute set it "
        "hands to ModelRunner cannot be checked; build the fake with literal "
        "keywords so this contract stays enforceable"
    )
    missing = reads - keywords
    assert not missing, (
        f"tests/{file_name}::{factory} is passed to ModelRunner but does not "
        f"provide {sorted(missing)}, which ModelRunner.__init__ reads off its "
        "config. The constructor is right and the fake is stale: add the "
        "attribute(s) to the fixture (a real Config exposes them), do not make "
        "the constructor tolerant of a config that cannot describe a model."
    )

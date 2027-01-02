"""``Config``'s aliases must stay class members.

Cycle 201159 added a module-level helper to ``config.py`` by inserting it right
after the ``vocab_size`` property -- and the insertion point swallowed the
``num_hidden_layers`` property that followed: it stayed indented four spaces, so
it became dead code *after* the helper's ``return``.  ``Config.num_hidden_layers``
then raised ``AttributeError`` while the full suite stayed green, because nothing
in-tree reads that alias.

Two pins: the alias surface is checked by name, and an AST scan refuses the shape
that caused it (a decorated class member nested inside any function), so the next
insertion into that module fails a test instead of quietly deleting a property.
"""

import ast
import inspect
from pathlib import Path

import mini_vllm.config as config_module
from mini_vllm.config import Config, token_id_upper_bound

#: Read-only aliases `Config` advertises; a caller is allowed to rely on all of them.
ALIASES = ("vocab_size", "num_hidden_layers")


def test_every_advertised_alias_is_still_a_property():
    for name in ALIASES:
        assert hasattr(Config, name), f"Config.{name} vanished"
        assert isinstance(getattr(Config, name), property), f"Config.{name} is not a property"


def test_the_token_id_helper_is_module_level():
    # ``getsouce`` of a nested function would be indented and its qualname prefixed.
    assert token_id_upper_bound.__qualname__ == "token_id_upper_bound"
    first = inspect.getsource(token_id_upper_bound).splitlines()[0]
    assert first.startswith("def token_id_upper_bound(")


def test_no_class_member_is_nested_inside_a_function():
    """The 201159 regression, as a shape rule over the whole module."""
    tree = ast.parse(Path(config_module.__file__).read_text(encoding="utf-8"))
    class_members = {
        node.name
        for stmt in tree.body
        if isinstance(stmt, ast.ClassDef)
        for node in stmt.body
        if isinstance(node, ast.FunctionDef)
    }
    assert "num_hidden_layers" in class_members
    assert "vocab_size" in class_members

    trapped: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name in class_members:
            continue
        for inner in ast.walk(node):
            if isinstance(inner, ast.FunctionDef) and any(
                getattr(decorator, "id", "") == "property"
                or getattr(decorator, "attr", "") == "property"
                for decorator in inner.decorator_list
            ):
                trapped.append(inner.name)
    assert trapped == [], f"properties nested inside a function are dead code: {trapped}"

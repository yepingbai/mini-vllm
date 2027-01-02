"""A300 -- a raised or caught exception name must resolve inside its own module."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_evidence as ce


def _repo(tmp_path, files):
    root = tmp_path / "repo"
    (root / "benchmarks" / "ledger").mkdir(parents=True)
    for name, text in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return str(root / "benchmarks" / "ledger" / "x.json")


def _scan(tmp_path, files):
    rep = []
    counts = []
    ce.check_exception_name(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_a_builtin_is_a_resolved_name(tmp_path):
    mod = "def f():\n    raise ValueError('no')\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_module_class_resolves(tmp_path):
    mod = "class EngineDead(Exception):\n    pass\n\n\ndef f():\n    raise EngineDead()\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_an_imported_name_resolves(tmp_path):
    mod = "from errors import EngineDead\n\n\ndef f():\n    raise EngineDead('x')\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_an_import_alias_resolves(tmp_path):
    mod = "import errors as err\n\n\ndef f():\n    try:\n        pass\n    except err.Dead:\n        pass\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 0]
    assert rep == []


def test_an_unbound_raise_warns(tmp_path):
    mod = "def f():\n    raise EngineDead('x')\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 1]
    assert len(rep) == 1
    assert rep[0]["check"] == "A300-exception-name"
    assert rep[0]["level"] == "WARN"
    assert rep[0]["line"] == ":2"
    assert "EngineDead" in rep[0]["msg"]


def test_an_unbound_handler_warns(tmp_path):
    mod = "def f():\n    try:\n        pass\n    except Timeout:\n        pass\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 1]
    assert len(rep) == 1
    assert "Timeout" in rep[0]["msg"]


def test_a_tuple_names_each_arm(tmp_path):
    mod = "def f():\n    try:\n        pass\n    except (ValueError, Timeout):\n        pass\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 2, 1]
    assert len(rep) == 1
    assert "Timeout" in rep[0]["msg"]


def test_an_attribute_is_another_modules_business(tmp_path):
    mod = "def f():\n    raise errors.EngineDead('x')\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 0]
    assert rep == []


def test_a_raised_call_is_read_through_the_function(tmp_path):
    mod = "def f():\n    raise EngineDead('boom')\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts[2] == 1


def test_a_parameter_counts_as_bound(tmp_path):
    mod = "def f(Err):\n    raise Err('x')\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_an_assignment_counts_as_bound(tmp_path):
    mod = "Dead = ValueError\n\n\ndef f():\n    raise Dead('x')\n"
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_exception_name(rep, [_repo(tmp_path, {})], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_archived_and_non_python_files_are_out_of_scope(tmp_path):
    files = {
        "scripts/results/old.py": "def f():\n    raise Nope('x')\n",
        "scripts/a.txt": "raise Nope('x')\n",
        "tests/b.py": "def f():\n    raise Nope('x')\n",
    }
    rep, counts = _scan(tmp_path, files)
    assert counts == [1, 1, 1]
    assert [f["path"].split("repo/")[-1] for f in rep] == ["tests/b.py"]


def test_every_bad_statement_is_reported(tmp_path):
    mod = (
        "def f():\n"
        "    raise First('a')\n"
        "\n"
        "\n"
        "def g():\n"
        "    try:\n"
        "        pass\n"
        "    except Second:\n"
        "        pass\n"
    )
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 2, 2]
    assert [f["line"] for f in rep] == [":2", ":8"]

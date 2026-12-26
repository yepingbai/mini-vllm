"""A299 -- a call may not send a keyword the function does not declare."""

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
    ce.check_call_signature(rep, [_repo(tmp_path, files)], counts)
    return rep, counts


def test_a_binding_call_is_clean(tmp_path):
    mod = (
        "def helper(a, b=2):\n"
        "    return a + b\n"
        "\n"
        "\n"
        "def run():\n"
        "    return helper(1, b=3)\n"
    )
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_counters_are_zeroed_first(tmp_path):
    rep = []
    counts = [9, 9, 9]
    ce.check_call_signature(rep, [_repo(tmp_path, {})], counts)
    assert counts == [0, 0, 0]
    assert rep == []


def test_an_unknown_keyword_warns(tmp_path):
    mod = (
        "def helper(a):\n"
        "    return a\n"
        "\n"
        "\n"
        "def run():\n"
        "    return helper(zzz=1)\n"
    )
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 1]
    assert {f["check"] for f in rep} == {"A299-call-signature"}
    assert all(f["level"] == "WARN" for f in rep)


def test_a_kwargs_receiver_accepts_any_keyword(tmp_path):
    mod = (
        "def helper(a, **kw):\n"
        "    return a\n"
        "\n"
        "\n"
        "def run():\n"
        "    return helper(1, zzz=2)\n"
    )
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_too_many_positional_arguments_warn(tmp_path):
    mod = (
        "def helper(a):\n"
        "    return a\n"
        "\n"
        "\n"
        "def run():\n"
        "    return helper(1, 2)\n"
    )
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 1]
    assert "positional" in rep[0]["msg"]


def test_a_varargs_receiver_accepts_extras(tmp_path):
    mod = (
        "def helper(*a):\n"
        "    return a\n"
        "\n"
        "\n"
        "def run():\n"
        "    return helper(1, 2, 3)\n"
    )
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_required_parameter_left_out_warns(tmp_path):
    mod = (
        "def helper(a, b):\n"
        "    return a\n"
        "\n"
        "\n"
        "def run():\n"
        "    return helper(1)\n"
    )
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 1]
    assert "never supplies b" in rep[0]["msg"]


def test_a_defaulted_parameter_may_be_left_out(tmp_path):
    mod = (
        "def helper(a, b=2):\n"
        "    return a\n"
        "\n"
        "\n"
        "def run():\n"
        "    return helper(1)\n"
    )
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_an_earlier_parameter_may_be_named(tmp_path):
    mod = (
        "def helper(a, b):\n"
        "    return a\n"
        "\n"
        "\n"
        "def run():\n"
        "    return helper(b=2, a=1)\n"
    )
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 0]
    assert rep == []


def test_a_missing_keyword_only_parameter_warns(tmp_path):
    mod = (
        "def helper(*, flag):\n"
        "    return flag\n"
        "\n"
        "\n"
        "def run():\n"
        "    return helper()\n"
    )
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 1, 1]
    assert "flag" in rep[0]["msg"]


def test_a_name_the_module_rebinds_is_not_a_call(tmp_path):
    mod = (
        "def helper(a):\n"
        "    return a\n"
        "\n"
        "\n"
        "helper = 3\n"
        "helper(1, 2)\n"
    )
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 0]
    assert rep == []


def test_a_parameter_that_shadows_the_name_is_skipped(tmp_path):
    mod = (
        "def helper(a):\n"
        "    return a\n"
        "\n"
        "\n"
        "def run(helper):\n"
        "    return helper(1, 2)\n"
    )
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod})
    assert counts == [1, 0, 0]
    assert rep == []


def test_message_names_the_function_and_the_keyword(tmp_path):
    mod = (
        "def helper(a):\n"
        "    return a\n"
        "\n"
        "\n"
        "def run():\n"
        "    return helper(zzz=1)\n"
    )
    rep, _ = _scan(tmp_path, {"scripts/a.py": mod})
    assert "helper" in rep[0]["msg"]
    assert "'zzz'" in rep[0]["msg"]


def test_a_spread_call_and_an_unparsable_file_are_silent(tmp_path):
    mod = (
        "def helper(a):\n"
        "    return a\n"
        "\n"
        "\n"
        "def run(*args, **kw):\n"
        "    return helper(*args, **kw)\n"
    )
    rep, counts = _scan(tmp_path, {"scripts/a.py": mod, "scripts/b.py": "def broken(:\n"})
    assert counts == [1, 0, 0]
    assert rep == []

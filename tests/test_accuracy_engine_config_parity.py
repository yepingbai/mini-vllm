"""The accuracy certificate must name the engine the gate actually timed.

``benchmarks/check_accuracy.py`` used to build ``LLMEngine(...)`` without
``enable_prefix_caching``, inheriting ``True`` from ``mini_vllm/config.py:47``,
while every timed case ran cache-off: ``scripts/run_gate.py`` appends
``--no-prefix-cache`` to the ``BenchServer`` command and the comparison records
``config.prefix_cache: false``.  The 12/12 verdict therefore described an engine
the perf gate never timed, and the accuracy payload had no engine section, so
the mismatch was invisible to every accuracy arm in ``check_evidence``.

These tests pin the repaired arrangement without loading a model and without
building an engine: they parse both builders and compare them key by key, so the
next field that drifts is caught even though nothing here imports ``torch``.
"""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACCURACY = ROOT / "benchmarks" / "check_accuracy.py"
BENCH_GATE = ROOT / "benchmarks" / "bench_gate.py"
RUN_GATE = ROOT / "scripts" / "run_gate.py"

#: The engine keys the accuracy certificate and the timed cases must share.
ENGINE_KEYS = {
    "device",
    "dtype",
    "max_model_len",
    "max_num_seqs",
    "max_num_batched_tokens",
    "kvcache_block_size",
    "num_kvcache_blocks",
    "enforce_eager",
    "enable_prefix_caching",
}


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(), filename=str(path))


def _assigned_dict(path: Path, name: str) -> ast.Dict:
    """The first ``name = {...}`` literal in ``path``."""
    for node in ast.walk(_parse(path)):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict):
            targets = {target.id for target in node.targets if isinstance(target, ast.Name)}
            if name in targets:
                return node.value
    raise AssertionError(f"{path.name} no longer defines {name} = {{...}}")


def _accuracy_engine_config() -> ast.Dict:
    return _assigned_dict(ACCURACY, "engine_config")


def _timed_engine_keywords() -> dict[str, ast.expr]:
    """The keyword arguments the timed server builds its engine from."""
    calls = [
        node
        for node in ast.walk(_parse(BENCH_GATE))
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "LLMEngine"
    ]
    assert len(calls) == 1, f"expected one LLMEngine(...) in bench_gate.py, found {len(calls)}"
    return {kw.arg: kw.value for kw in calls[0].keywords if kw.arg}


def _literal_dict(node: ast.Dict) -> dict[str, ast.expr]:
    entries = {}
    for key, value in zip(node.keys, node.values):
        if not isinstance(key, ast.Constant) or not isinstance(key.value, str):
            raise AssertionError(f"non-literal engine key in {ast.unparse(key)}")
        entries[key.value] = value
    return entries


def test_accuracy_engine_names_every_timed_key() -> None:
    """Accuracy and the timed server build the same engine, key for key."""
    accuracy_keys = set(_literal_dict(_accuracy_engine_config()))
    timed_keys = set(_timed_engine_keywords())
    assert accuracy_keys == timed_keys, (
        "accuracy engine and timed engine diverge: "
        f"only-in-accuracy={sorted(accuracy_keys - timed_keys)} "
        f"only-in-timed={sorted(timed_keys - accuracy_keys)}"
    )
    assert accuracy_keys == ENGINE_KEYS


def test_shared_literal_values_agree() -> None:
    """Every literal key carries the same value on both sides."""
    accuracy = _literal_dict(_accuracy_engine_config())
    timed = _timed_engine_keywords()
    for key in sorted(ENGINE_KEYS - {"enable_prefix_caching"}):
        expected = ast.literal_eval(accuracy[key])
        actual = ast.literal_eval(timed[key])
        assert expected == actual, f"{key}: accuracy={expected!r} timed={actual!r}"


def test_prefix_cache_is_off_on_both_sides() -> None:
    """The certificate and the timed cases must agree that caching is off.

    The accuracy side says it as a literal; the timed side flips the flag that
    ``scripts/run_gate.py`` passes to the benchmark, so both ends are pinned here
    and neither can drift back to the ``config.py`` default of ``True``.
    """
    accuracy = _literal_dict(_accuracy_engine_config())
    assert accuracy["enable_prefix_caching"].value is False, (
        "accuracy engine no longer pins enable_prefix_caching to a literal False: "
        f"{ast.unparse(accuracy['enable_prefix_caching'])}"
    )
    timed = _timed_engine_keywords()
    assert ast.unparse(timed["enable_prefix_caching"]) == "not ARGS.no_prefix_cache"

    server_flags = set()
    for node in ast.walk(_parse(RUN_GATE)):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.List):
            literals = set()
            for element in node.value.elts:
                for inner in ast.walk(element):
                    if isinstance(inner, ast.Constant) and isinstance(inner.value, str):
                        literals.add(inner.value)
            # The timed-server command is the one that starts the benchmark in
            # serve mode; its script path is built from a ROOT constant.
            if "--serve" in literals:
                server_flags = literals
    assert "--no-prefix-cache" in server_flags, (
        "scripts/run_gate.py no longer times the cases with the prefix cache off; "
        f"flags={sorted(server_flags)}"
    )


def test_accuracy_payload_records_the_engine_it_built() -> None:
    """A verdict without the engine it judged cannot be audited."""
    payload = _literal_dict(_assigned_dict(ACCURACY, "payload"))
    assert "engine_config" in payload, "accuracy payload does not record engine_config"
    assert ast.unparse(payload["engine_config"]) == "dict(engine_config)"


def test_accuracy_script_still_parses() -> None:
    """A smoke check that the edited script still builds its parser."""
    proc = subprocess.run(
        [sys.executable, str(ACCURACY), "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    assert "--allow-approx" in proc.stdout

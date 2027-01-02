"""Read-only probe: (a) prototype the pin preflight message, (b) prove the
negative control (an extra derived G4=false row) is invisible to unfixed
main() and would be caught by the proposed one."""
import ast, copy, sys, types
sys.path.insert(0, '/data/home/lucasbai/code/mini-vllm')
from scripts import prelease_publish as pp
from scripts import gate_registry as reg

PIN = '/data/home/lucasbai/code/mini-vllm/tests/test_gate_registry.py'

def pinned(path=PIN):
    tree = ast.parse(open(path, encoding='utf-8').read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, 'id', '') == 'MEASURED_UNSTABLE' for t in node.targets):
            return ast.literal_eval(node.value)
    return ()

def unstable_pin_problem(registry, path=PIN):
    pinned_ids = pinned(path)
    if not pinned_ids:
        return 'pin unreadable'
    derived = [r['run_id'] for r in registry['entries'] if r['structural_g4'] is False]
    if derived == list(pinned_ids):
        return None
    missing = [r for r in derived if r not in pinned_ids]
    extra = [r for r in pinned_ids if r not in derived]
    lines = [f"pin: tests/test_gate_registry.py:MEASURED_UNSTABLE has {len(pinned_ids)} ids, "
             f"the registry derives {len(derived)}"]
    if missing:
        lines.append(f"  derived G4=false but not pinned : {', '.join(missing)}")
    if extra:
        lines.append(f"  pinned but no longer derived    : {', '.join(extra)}")
    lines.append("  paste this into tests/test_gate_registry.py (order is the assertion, do not sort):")
    lines.append("MEASURED_UNSTABLE = (")
    for rid in derived:
        lines.append(f'    "{rid}",')
    lines.append(")")
    return "\n".join(lines)

real = reg.build_registry()
print("A) real tree ->", "None (clean)" if unstable_pin_problem(real) is None else "PROBLEM")

bug = copy.deepcopy(real)
bug['entries'].append({'run_id': '225740x', 'created_at': '9999', 'decision': 'rejected',
                       'recorded_g4': True, 'structural_g4': False, 'metrics': 'measured',
                       'status': 'measured_unstable', 'evidence': 'comparison.json', 'exempt': False})
msg = unstable_pin_problem(bug)
print("B) simulated new G4=false row ->\n" + msg[:600])

# paste-block round trip: the generated tuple must compare equal to the derived order
block = msg.split("MEASURED_UNSTABLE = ", 1)[1]
print("C) paste round-trips in derived order ->", list(ast.literal_eval(block)) ==
      [r['run_id'] for r in bug['entries'] if r['structural_g4'] is False])

# D) negative control: does unfixed main() notice? registry with one extra false row.
fake = copy.deepcopy(real)
fake['entries'].append(dict(bug['entries'][-1], run_id='999999'))
fake['summary'] = dict(fake['summary'])
def build(*a, **k): return fake
def write(*a, **k): return fake
def boom(*a, **k): raise AssertionError('wrote')
pp.git = lambda *a, **k: 'prerelease'
pp.unrecorded_gate_dir = lambda *a, **k: None
pp.unrecorded_run = lambda *a, **k: None
pp.unreadable_release_manifest = lambda *a, **k: None
pp.violation_before_freeze = lambda *a, **k: None
pp.published_tree_problem_before_freeze = lambda *a, **k: None
pp.archive_proposal_mismatches = lambda *a, **k: []
pp.run_tree_problem = lambda *a, **k: None
pp.ledger_history_violations = lambda *a, **k: []
pp.stamp_run_tree = lambda *a, **k: ([], None)
pp.unfrozen_bundles = lambda *a, **k: []
pp.stale_derived_paths = lambda *a, **k: []
pp.summarise = lambda *a, **k: 'summary'
pp.py = lambda *a, **k: None
pp.run = lambda *a, **k: types.SimpleNamespace(stdout='', stderr='', returncode=0)
pp.gate_registry.build_registry = build
pp.gate_registry.write_registry = write
sys.argv = ['prelease_publish.py', '--no-trend', '--no-dashboard']
rc = pp.main()
print("D) unfixed main() with derived={31+999999} vs pin={31} -> rc =", rc,
      "| the mismatch is invisible to the cycle that causes it:", rc == 0)

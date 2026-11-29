#!/usr/bin/env bash
# Local performance CI for the 10-minute optimization cycle.
#
#   scripts/ci_local.sh --baseline-ref prerelease --out /tmp/cycle
#
# Runs: unit tests -> paired ABBA perf gate -> golden accuracy -> comparison.json.
# Exit code 0 only if every gate passes.  This is intentionally not run on
# GitHub-hosted runners: real CPU numbers need the fixed benchmark host.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BASELINE_REF="prerelease"
OUT="/tmp/mini-vllm-cycle"
MODEL="${MINI_VLLM_BENCH_MODEL:-/data/home/lucasbai/models/Qwen3-0.6B}"
THREADS=8
REPS=1
ROUNDS=2
SKIP_TESTS=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --baseline-ref) BASELINE_REF="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --model) MODEL="$2"; shift 2 ;;
    --threads) THREADS="$2"; shift 2 ;;
    --reps) REPS="$2"; shift 2 ;;
    --rounds) ROUNDS="$2"; shift 2 ;;
    --skip-tests) SKIP_TESTS=1; shift ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

mkdir -p "$OUT"
STATUS=0
START=$(date +%s)

echo "== 1/2 unit tests =="
if [[ "$SKIP_TESTS" == "1" ]]; then
  echo '{"passed": null, "skipped": true}' > "$OUT/pytest.json"
else
  if pytest -q 2>&1 | tee "$OUT/pytest.log"; then
    echo '{"passed": true}' > "$OUT/pytest.json"
  else
    echo '{"passed": false}' > "$OUT/pytest.json"
    STATUS=1
  fi
fi

echo "== 2/2 paired performance + accuracy gate =="
if python scripts/run_gate.py \
  --baseline-ref "$BASELINE_REF" \
  --candidate-repo "$ROOT" \
  --model "$MODEL" \
  --out "$OUT" \
  --threads "$THREADS" \
  --reps "$REPS" \
  --rounds "$ROUNDS" \
  --accuracy 2>&1 | tee "$OUT/gate.log"; then
  GATE=0
else
  GATE=1
  STATUS=1
fi

END=$(date +%s)
echo
echo "== summary =="
if [[ -f "$OUT/comparison.json" ]]; then
  python - "$OUT/comparison.json" "$((END - START))" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
print(f"perf_index = {data.get('perf_index')}")
print(f"passed     = {data.get('passed')}")
print(f"accuracy   = {(data.get('accuracy') or {}).get('exact')}/{(data.get('accuracy') or {}).get('total')}")
print(f"reasons    = {data.get('failure_reasons')}")
print(f"duration   = {sys.argv[2]}s")
print(f"artifact   = {sys.argv[1]}")
PY
else
  echo "no comparison.json (gate failed before producing it)"
fi

exit "$STATUS"

#!/bin/sh
# The only trustworthy pre-gate probe: drive the gate's own case machinery.
#   sh serve_probe.sh decode_b8 8 2
# (case, threads, reps) -- prints one JSON line with decode_tok_s / itl_p50_ms.
set -e
cd "$(dirname "$0")/../../../.."
echo "{\"case\":\"$1\",\"reps\":${3:-1}}" | \
  python benchmarks/bench_gate.py --model /data/home/lucasbai/models/Qwen3-0.6B \
    --threads "$2" --serve --out "/tmp/serve_probe-$1-$2.json"

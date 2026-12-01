#!/usr/bin/env bash
# One-command dev stack: engine -> graft install -> policy -> console.
# Requires `gg` on PATH (or GG=/path/to/gg.exe).
set -euo pipefail
cd "$(dirname "$0")/.."

GG=${GG:-gg}
command -v "$GG" >/dev/null || { echo "gg not found; set GG=/path/to/gg.exe"; exit 1; }

wait_for() {
  local log=$1 lines=${2:-60}
  for _ in $(seq 1 "$lines"); do
    grep -q "Explore your module" "$log" 2>/dev/null && return 0
    sleep 1
  done
  echo "timeout waiting for $log"; tail -20 "$log"; return 1
}

echo "== engine (8080)"
( cd services && "$GG" --modules ./core --runtime python --port 8080 --httpPort 8081 \
    --mcpBaseClass argus_core.FusionEngine > gateway-core.log 2>&1 & )
wait_for services/gateway-core.log

python scripts/patch-gma.py services >/dev/null 2>&1 || true

echo "== policy build + graft"
npm --prefix services/policy install --silent
bash scripts/install-grafts.sh
npm --prefix services/policy run build

echo "== policy (8090)"
( cd services && "$GG" --modules ./policy --runtime nodejs --port 8090 --httpPort 8091 \
    --mcpBaseClass index.PolicyService > gateway-policy.log 2>&1 & )
wait_for services/gateway-policy.log

echo "== console"
bash scripts/install-grafts.sh
npm --prefix web install --silent
exec npm --prefix web run dev -- --port 5180

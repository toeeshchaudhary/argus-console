#!/usr/bin/env bash
# One-shot readiness check for demo day.
set -uo pipefail
cd "$(dirname "$0")/.."

ok=0; fail=0
say() { printf '%-34s %s\n' "$1" "$2"; }
need() { if eval "$2" >/dev/null 2>&1; then say "$1" "OK"; ok=$((ok+1)); else say "$1" "FAIL"; fail=$((fail+1)); fi; }

need "engine gateway :8080" "netstat -ano | grep -q ':8080 .*LISTENING'"
need "policy gateway :8090" "netstat -ano | grep -q ':8090 .*LISTENING'"
need "console :5181" "netstat -ano | grep -q ':5181 .*LISTENING'"
need "engine MCP tools" "python scripts/mcp-probe.py 8080 | grep -q '18 tools'"
need "policy MCP tools" "python scripts/mcp-probe.py 8090 | grep -q '10 tools'"
need "engine tests" "python services/core/tests/test_core.py | grep -q '11 tests passed'"

echo
echo "$ok ok, $fail failed"
[ "$fail" -eq 0 ]

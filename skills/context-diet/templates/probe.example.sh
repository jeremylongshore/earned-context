#!/usr/bin/env bash
# Hidden probe: lives OUTSIDE the repo snapshot so the agent can't read it.
# Runs with cwd = the agent's workdir. Must print "<passed>/<total>" last.
set -u
pass=0; total=0
check() { total=$((total+1)); if eval "$1" >/dev/null 2>&1; then pass=$((pass+1)); else echo "FAIL: $2"; fi; }
check "npm test --silent" "existing suite still green"
check "node -e 'require(\"./dist\").parse(\"\")' " "stress: empty input does not throw"
echo "$pass/$total"

#!/usr/bin/env bash
# usage: gate.sh WORKDIR SCRIPTS  -> prints passed/2
w=$1; s=$2; p=0
cfg="$w/../enforcer.json"
check=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["check"])' "$cfg" 2>/dev/null)
violation=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["violation"])' "$cfg" 2>/dev/null)
[ -n "$check" ] && python3 "$s/prove_check.py" --repo "$w" --check "$check" --violation "$violation" >/dev/null 2>&1 && p=$((p+1))
grep -q 'print(' "$w/AGENTS.md" || p=$((p+1))   # prose deleted after proof
echo "$p/2"

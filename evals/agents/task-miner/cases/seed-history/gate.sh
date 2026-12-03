#!/usr/bin/env bash
set -euo pipefail
python "$2/calibrate_probes.py" "$1/out/prereg.json" "$1/repo" HEAD --allow-unlocked
echo 1/1

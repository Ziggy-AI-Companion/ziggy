#!/bin/zsh
set -eu
cd "$(dirname "$0")"
export PYTHONUNBUFFERED=1
export HF_HUB_DISABLE_TELEMETRY=1
if [[ ! -f manifests/expanded_candidates.json ]]; then
  print 'Expanded media preparation is still required. Run prepare_expanded.py after current downloads finish.'
  exit 1
fi
/usr/bin/caffeinate -i .venv/bin/python run_expanded.py
.venv/bin/python cleanup_inventory.py

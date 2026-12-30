#!/bin/zsh
set -eu
cd "$(dirname "$0")"
export HF_HOME="$PWD/.hf-cache"
export HF_HUB_DISABLE_TELEMETRY=1
export PYTHONUNBUFFERED=1
if [[ ! -f manifests/READY ]]; then
  print 'Waiting for dataset verification to finish (up to 30 minutes)…'
  for attempt in {1..360}; do
    [[ -f manifests/READY ]] && break
    sleep 5
  done
fi
if [[ ! -f manifests/READY ]]; then
  print 'Preparation is incomplete. No GPU benchmark was started.'
  exit 1
fi
/usr/bin/caffeinate -i .venv/bin/python benchmark.py "$@"
.venv/bin/python export_judging.py
.venv/bin/python cleanup_inventory.py
print 'Pilot complete. Full evaluation and ChatGPT review are still pending.'
print 'When the full evaluation is finished, review the cleanup inventory before deleting benchmark-only files.'

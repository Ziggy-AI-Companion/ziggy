#!/bin/zsh
set -eu
cd "$(dirname "$0")"
export PYTHONUNBUFFERED=1
export HF_HUB_DISABLE_TELEMETRY=1
# Keep the whole Terminal workflow awake, without changing system settings.
if [[ "${1:-}" != "--awake" ]]; then
  exec /usr/bin/caffeinate -i /bin/zsh "$0" --awake
fi
.venv/bin/python study.py

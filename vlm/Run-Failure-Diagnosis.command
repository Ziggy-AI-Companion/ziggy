#!/bin/zsh
set -eu
cd "$(dirname "$0")"
printf 'Stop the live app server first to release GPU memory. Offline diagnostics; no camera, speech, downloads or external alerts.\n'
export HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 DO_NOT_TRACK=1
/usr/bin/caffeinate -i .venv/bin/python failure_diagnosis/run.py

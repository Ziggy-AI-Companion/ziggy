#!/bin/zsh
set -eu
cd "$(dirname "$0")"
export HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 DO_NOT_TRACK=1
printf 'Stop the live app server first. V3 validation; earlier results remain unchanged.\n'
/usr/bin/caffeinate -i .venv/bin/python safety_evaluation/replay_v3.py --partition validation

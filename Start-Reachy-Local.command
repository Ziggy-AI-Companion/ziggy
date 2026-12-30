#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")"
echo "This starts Reachy’s local conversation, camera and safety monitoring."
echo "Leave the window open. Press Control-C to stop."
exec vlm/.venv/bin/python -Bs -u experiments/reachy-official/run.py

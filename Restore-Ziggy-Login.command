#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")"
exec vlm/.venv/bin/python -Bs -u experiments/reachy-official/activate.py restore

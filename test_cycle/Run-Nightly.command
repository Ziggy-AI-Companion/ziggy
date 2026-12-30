#!/bin/bash
set -eu
cd "$(dirname "$0")"
exec /usr/bin/caffeinate -i ../vlm/.venv/bin/python nightly.py "$@"

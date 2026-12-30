#!/bin/bash
set -eu
cd "$(dirname "$0")/../live_fall_test"
umask 077
exec /usr/bin/caffeinate -i ../vlm/.venv/bin/python replay_room.py "$@"

#!/bin/bash
set -eu
cd "$(dirname "$0")"
exec ../vlm/.venv/bin/python background.py enable

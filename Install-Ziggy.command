#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")"
exec ./vlm/.venv/bin/python -IB hands_free/install.py install

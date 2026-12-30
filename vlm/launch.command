#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export UV_PYTHON_INSTALL_DIR="$PWD/.runtime/python"
export UV_CACHE_DIR="$PWD/.cache/uv"
export HF_HOME="$PWD/models/huggingface"
export HF_HUB_DISABLE_TELEMETRY=1
export DO_NOT_TRACK=1
mkdir -p .tools .runtime .cache models logs
if [ ! -x .tools/uv ]; then
  echo 'Installing the local uv launcher from Astral (about 14 MB)...'
  curl -fL https://github.com/astral-sh/uv/releases/download/0.13.4/uv-aarch64-apple-darwin.tar.gz -o .tools/uv.tar.gz
  tar -xzf .tools/uv.tar.gz -C .tools --strip-components=1
fi
echo 'Preparing Python 3.12 and the pinned environment...'
.tools/uv sync --frozen --extra inference
echo 'Open http://127.0.0.1:8765 — select Desk Pro and load your model setup.'
echo 'Gemma 4 12B is the default for video and conversation. Both roles share the same weights.'
echo 'Press Control-C here to stop the application.'
echo 'Checking Metal access...'
.venv/bin/python -c 'import mlx.core as mx; print("Metal GPU:", mx.metal.is_available()); print(mx.device_info())'
echo 'Open the address above once the server reports that it is running.'
exec .venv/bin/python app.py

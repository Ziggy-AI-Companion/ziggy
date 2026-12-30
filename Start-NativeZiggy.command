#!/bin/bash
set -euo pipefail
umask 077
project_dir="$(cd "$(dirname "$0")" && pwd)"
cd "$project_dir/vlm"
export PYTHONPATH="$project_dir/live_observation:$PWD"
export HF_HOME="$PWD/models/huggingface" HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 DO_NOT_TRACK=1
export VLM_PORT=8768 VLM_AUTOLOAD_DEFAULTS=1 NATIVE_ZIGGY=1
export ZIGGY_DATA_DIR="$PWD/data" TRANSFORMERS_OFFLINE=1
# Keep test recordings, history, settings and downloaded weights separate.
export VLM_TEST_RECORDINGS_DIR="$project_dir/live_observation/recordings"
export ZIGGY_REACHY_HOST="${ZIGGY_REACHY_HOST:-10.77.0.2}"
case "${1:-}" in
  --cosmos) export ZIGGY_COSMOS_DEMO=1 ;;
  '') unset ZIGGY_COSMOS_DEMO ;;
  *) echo 'Usage: ./Start-NativeZiggy.command [--cosmos]' >&2; exit 2 ;;
esac
unset VLM_BENCHMARK_REVIEW_DIR
for port in 8767 8768; do
  if /usr/sbin/lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1 ||
      /usr/bin/nc -4 -z -G 1 127.0.0.1 "$port" >/dev/null 2>&1; then
    echo "A Ziggy session is already listening on port $port. Close it before starting another."
    exit 1
  fi
done
printf '%s\n' 'Native Ziggy · http://127.0.0.1:8768/record-room' 'Select Start video monitoring when you are ready. Do not use another Reachy app at the same time.'
mkdir -p "$ZIGGY_DATA_DIR"
printf "%s\n" "$$" > "$ZIGGY_DATA_DIR/native-server.pid"
exec .venv/bin/python -B -m uvicorn record_server:app --host 127.0.0.1 --port "$VLM_PORT" --no-access-log

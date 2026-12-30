#!/bin/bash
set -eu
cd "$(dirname "$0")"
tools_dir="$PWD"
cd ../vlm
umask 077
export PYTHONPATH="$tools_dir:$PWD" HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 DO_NOT_TRACK=1
unset VLM_BENCHMARK_REVIEW_DIR
export VLM_PORT=8766 VLM_AUTOLOAD_DEFAULTS=1
url="http://127.0.0.1:$VLM_PORT/record-room"
recorder_ready() {
  curl --noproxy '*' -fsS --max-time 2 "$url" 2>/dev/null | grep -F 'src="/room-capture.js"' >/dev/null
}
if recorder_ready; then
  echo "The manual test app is already running. Use your existing tab or bookmark: $url"
  exit 0
fi
if lsof -nP -iTCP:"$VLM_PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Port $VLM_PORT is occupied, but the manual test page is unavailable at $url." >&2
  exit 1
fi
.venv/bin/python -c 'import mlx.core as mx; assert mx.metal.is_available(), "Metal unavailable"'
.venv/bin/python -m uvicorn record_server:app --host 127.0.0.1 --port "$VLM_PORT" --no-access-log &
server=$!; observer=''
cleanup(){ kill "$server" 2>/dev/null || true; if [ -n "$observer" ]; then kill "$observer" 2>/dev/null || true; fi; }
trap cleanup EXIT
trap 'exit 130' INT TERM
for n in {1..100}; do
 kill -0 "$server" || exit 1
 if recorder_ready; then
  .venv/bin/python "$tools_dir/watch.py" --port "$VLM_PORT" --minutes 20 & observer=$!
  echo "Open $url · Once Gemma is ready, start monitoring, then use Start test / End test. Monitoring continues after End test."
  open -a 'Google Chrome' "$url" || open "$url"
  wait "$server"; exit
 fi
 sleep .2
done
echo 'Live recorder failed to become ready.' >&2;exit 1

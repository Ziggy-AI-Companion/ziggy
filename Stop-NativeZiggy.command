#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/vlm"
pid_file="data/native-server.pid"
pid="$(cat "$pid_file" 2>/dev/null || true)"
if ! [[ "$pid" =~ ^[1-9][0-9]+$ ]] ||
   ! /usr/sbin/lsof -nP -a -p "$pid" -iTCP:8768 -sTCP:LISTEN -t 2>/dev/null | grep -qx "$pid" ||
   ! /usr/sbin/lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | grep -Fxq "n$PWD" ||
   ! /bin/ps -p "$pid" -o command= | grep -Fq -- '-m uvicorn record_server:app --host 127.0.0.1 --port 8768 --no-access-log'; then
  echo 'No matching Native Ziggy session found. Nothing was stopped.'
  exit 0
fi
kill -INT "$pid"
for i in {1..50}; do
  if ! kill -0 "$pid" 2>/dev/null; then
    rm -f "$pid_file"
    echo 'Native Ziggy stopped. The regular Ziggy setup is unchanged.'
    exit 0
  fi
  sleep .2
done
echo 'The trial is still closing. Wait for it to stop before starting another session.'
exit 1

#!/bin/bash
set -u
cd "$(dirname "$0")"
echo "Starting the visible floor replay. Chrome opens after the replay slot and GPU are available."
if [[ "${1:-}" == "--recover-stalled" ]]; then
  shift
  ../vlm/.venv/bin/python recover_trial.py || exit $?
fi
for ((i=0; i<=60; i++)); do
  bash ./Run-Live-Fall-Test.command --suite floor-scenario "$@"
  status=$?
  if [ "$status" -ne 75 ]; then exit "$status"; fi
  if [ "$i" -eq 0 ]; then echo 'Waiting up to 10 minutes for the active replay; Control-C cancels.'; fi
  if [ "$i" -lt 60 ]; then sleep 10; fi
done
echo 'Replay still busy; no scenario was started.' >&2
exit 75

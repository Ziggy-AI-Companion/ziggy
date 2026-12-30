#!/bin/bash
set -u
cd "$(dirname "$0")"
status=0
for suite in daily falls; do
  bash ./Run-Live-Fall-Test.command --policy current --suite "$suite" || status=$?
done
exit "$status"

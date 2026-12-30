#!/bin/bash
# This private trial must never bind the production Ziggy port.
exec "$(dirname "$0")/Start-NativeZiggy.command" "$@"

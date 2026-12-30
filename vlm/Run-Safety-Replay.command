#!/bin/zsh
set -eu
cd "$(dirname "$0")"
echo 'Safety replay: stop live app video/audio and its server first to release model memory.'
echo 'This runs all local benchmark media twice (RAG off/on), using isolated history and incident logs.'
echo 'No camera, microphone, speech playback, downloads or external alerts. Control-C stops; rerun resumes.'
export HF_HUB_OFFLINE=1
export HF_HUB_DISABLE_TELEMETRY=1
export DO_NOT_TRACK=1
.venv/bin/python safety_evaluation/replay.py

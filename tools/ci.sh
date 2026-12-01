#!/usr/bin/env bash
# CI entry point (C§9). Default: unit tests. --full adds the ffmpeg and blender tests, which skip
# themselves when `doctor` fails. Pyright runs when it is installed.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=".venv/bin/python"

if command -v pyright >/dev/null 2>&1; then
    pyright orchestrator
fi

if [[ "${1:-}" == "--full" ]]; then
    "$PY" -m pytest -q -m "unit or ffmpeg or blender"
else
    "$PY" -m pytest -q -m unit
fi

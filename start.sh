#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ] || [ -f .venv/.installing ]; then
    if ! command -v python3.14 >/dev/null; then
        echo "Install Python 3.14 with venv and Git first." >&2
        exit 1
    fi
    python3.14 install.py
fi
exec .venv/bin/python -m backend.server "$@"

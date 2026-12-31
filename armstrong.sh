#!/usr/bin/env bash
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE" && PYTHONPATH="$HERE" exec "$HERE/venv/bin/python" -m armstrong "$@"

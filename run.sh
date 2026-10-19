#!/usr/bin/env bash
# AnimationForge AI - one-command launcher (macOS / Linux)
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip >/dev/null
  .venv/bin/python -m pip install -e .
fi
[ -f .env ] || cp .env.example .env
echo "AnimationForge AI -> http://127.0.0.1:8000"
exec .venv/bin/python -m apps.api.main

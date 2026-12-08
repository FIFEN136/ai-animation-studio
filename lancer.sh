#!/bin/bash
# Lance backend + interface (http://localhost:8000). Nécessite Python 3.11+ et ffmpeg.
set -e; cd "$(dirname "$0")/backend"
[ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; }
echo "→ http://localhost:8000   (journaux : ../storage/logs/app.log)"
exec .venv/bin/python -m uvicorn app.main:app --port 8000

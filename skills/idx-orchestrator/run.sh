#!/bin/bash
# Usage: run.sh [--user <sender id>]   (message on stdin)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
mkdir -p "$ROOT/data" && echo "$(date "+%F %T") idx-orchestrator" >> "$ROOT/data/skill_calls.log"
exec "$ROOT/venv/bin/python" -W ignore "$ROOT/src/whatsapp.py" "$@"

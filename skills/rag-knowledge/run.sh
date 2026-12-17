#!/bin/bash
# Usage: run.sh   (question on stdin)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
mkdir -p "$ROOT/data" && echo "$(date "+%F %T") rag-knowledge" >> "$ROOT/data/skill_calls.log"
exec "$ROOT/venv/bin/python" -W ignore "$ROOT/src/rag.py" ask

#!/bin/bash
# Usage: run.sh [--user <sender id>] [--top N]   (target listing on stdin: MLS#, "the 2nd one", or address)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
mkdir -p "$ROOT/data" && echo "$(date "+%F %T") recommend-similar" >> "$ROOT/data/skill_calls.log"
exec "$ROOT/venv/bin/python" -W ignore "$ROOT/src/recommend.py" "$@"

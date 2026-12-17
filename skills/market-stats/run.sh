#!/bin/bash
# Usage: run.sh [--months N]   (market question on stdin)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
mkdir -p "$ROOT/data" && echo "$(date "+%F %T") market-stats" >> "$ROOT/data/skill_calls.log"
exec "$ROOT/venv/bin/python" -W ignore "$ROOT/src/market_stats.py" "$@"

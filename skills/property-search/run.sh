#!/bin/bash
# Usage: run.sh search [--page N] [--limit N] [--sort price_asc|price_desc|newest]   (request on stdin)
#        run.sh comps  [--months N]                                                  (city on stdin)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
mkdir -p "$ROOT/data" && echo "$(date "+%F %T") property-search $*" >> "$ROOT/data/skill_calls.log"
exec "$ROOT/venv/bin/python" -W ignore "$ROOT/src/property_search.py" "$@"

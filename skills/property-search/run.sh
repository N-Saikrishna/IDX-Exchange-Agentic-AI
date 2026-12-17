#!/bin/bash
# Usage: run.sh chat   --user <sender id>                                            (message on stdin)
#        run.sh search [--page N] [--limit N] [--sort price_asc|price_desc|newest]   (request on stdin)
#        run.sh comps  [--months N]                                                  (city on stdin)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
mkdir -p "$ROOT/data" && echo "$(date "+%F %T") property-search ${1:-}" >> "$ROOT/data/skill_calls.log"
if [ "${1:-}" = "chat" ]; then
  shift
  exec "$ROOT/venv/bin/python" -W ignore "$ROOT/src/conversation.py" "$@"
fi
exec "$ROOT/venv/bin/python" -W ignore "$ROOT/src/property_search.py" "$@"

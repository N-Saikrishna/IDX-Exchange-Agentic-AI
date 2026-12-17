#!/bin/bash
# Reads a free-text property request on stdin and prints the parsed filters as JSON.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
mkdir -p "$ROOT/data" && echo "$(date "+%F %T") property-query-parser called" >> "$ROOT/data/skill_calls.log"
exec "$ROOT/venv/bin/python" -W ignore "$ROOT/src/nl_parser.py"

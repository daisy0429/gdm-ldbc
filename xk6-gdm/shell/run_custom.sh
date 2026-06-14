#!/bin/bash
set -e

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
K6="${SCRIPT_DIR}/../k6"

if [ ! -f "$K6" ]; then
    echo "k6 binary not found at $K6. Run build.sh first."
    exit 1
fi

CYPHER=${1:-"MATCH (n) RETURN COUNT(n)"}
VUS=${2:-10}
DURATION=${3:-30s}

echo "=== Custom query: VUs=$VUS, Duration=$DURATION ==="
echo "Query: $CYPHER"
"$K6" run -u "$VUS" -d "$DURATION" \
    --env QueryCypher="$CYPHER" \
    "${SCRIPT_DIR}/../example/perf/ldbc-query.js"

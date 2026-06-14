#!/bin/bash
set -e

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
K6="${SCRIPT_DIR}/../k6"

if [ ! -f "$K6" ]; then
    echo "k6 binary not found at $K6. Run build.sh first."
    exit 1
fi

DURATION=${DURATION:-60s}
VUS=${VUS:-100}

echo "=== LDBC benchmark: $VUS VUs, $DURATION ==="
for step in 1 2 3; do
    echo "--- Step $step ---"
    "$K6" run -u "$VUS" -d "$DURATION" "${SCRIPT_DIR}/../example/read/query-step${step}.js"
done

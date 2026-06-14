#!/bin/bash
set -e

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
K6="${SCRIPT_DIR}/../k6"

if [ ! -f "$K6" ]; then
    echo "k6 binary not found at $K6. Run build.sh first."
    exit 1
fi

echo "=== Smoke test: single VU, 10s ==="
"$K6" run -u 1 -d 10s "${SCRIPT_DIR}/../example/read/return1.js"

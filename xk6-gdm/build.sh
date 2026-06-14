#!/bin/bash
set -e

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
cd "$SCRIPT_DIR"

# Build the custom k6 binary with xk6
# Requires: go install go.k6.io/xk6/cmd/xk6@latest
xk6 build v0.0.1 \
  --with cypher="./" \
  --replace gdm-bench/xk6-util=../xk6-util

echo "Build complete. Binary: ./k6"

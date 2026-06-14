#!/bin/bash
set -e

# setup.sh — Install Go, xk6, Python dependencies, and build k6 binary

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
PROJECT_DIR=$(dirname ${SCRIPT_DIR})

echo "=== Setting up gdm-bench ==="

# Check Go
if ! command -v go > /dev/null 2>&1; then
    echo "ERROR: Go is not installed. Please install Go 1.23+ first."
    exit 1
fi

echo "Go version: $(go version)"

# Install xk6
if ! command -v xk6 > /dev/null 2>&1; then
    echo "Installing xk6..."
    go install go.k6.io/xk6/cmd/xk6@latest
else
    echo "xk6 already installed"
fi

# Build custom k6 binary
echo "Building custom k6 binary..."
cd "${PROJECT_DIR}/xk6-gdm"
bash build.sh

# Move k6 binary to scripts/
if [ -f "${PROJECT_DIR}/xk6-gdm/k6" ]; then
    mkdir -p "${PROJECT_DIR}/scripts"
    cp "${PROJECT_DIR}/xk6-gdm/k6" "${PROJECT_DIR}/scripts/k6"
    echo "k6 binary built and copied to scripts/k6"
fi

# Install Python dependencies
echo "Installing Python dependencies..."
if [ -f "${PROJECT_DIR}/requirements.txt" ]; then
    pip3 install -r "${PROJECT_DIR}/requirements.txt"
fi

echo "=== Setup complete ==="
echo "Next steps:"
echo "  1. cp env .env && edit .env with your GDM connection details"
echo "  2. python3 run.py health"
echo "  3. python3 run.py stress run --dry-run"

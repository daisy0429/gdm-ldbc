#!/bin/bash
set -e

# gdm-datagen.sh — LDBC SNB data generation wrapper

SCALE=1
OUTPUT=""
VID="int"

while [[ $# -gt 0 ]]; do
  case $1 in
    --scale)
      SCALE="$2"
      shift 2
      ;;
    --output)
      OUTPUT="$2"
      shift 2
      ;;
    --vid)
      VID="$2"
      shift 2
      ;;
    *)
      echo "Unknown option: $1"
      exit 1
      ;;
  esac
done

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)

if [ -z "$OUTPUT" ]; then
  OUTPUT="${SCRIPT_DIR}/output/ldbc-sf${SCALE}"
fi

mkdir -p "$OUTPUT"

# Run generate
export scaleFactor="$SCALE"
bash "${SCRIPT_DIR}/scripts/generate-data.sh"

# Run split
bash "${SCRIPT_DIR}/scripts/split-data.sh"

# Copy to output
cp -r "${SCRIPT_DIR}/target/data/test_data"/* "$OUTPUT/"

echo "Data generated at: $OUTPUT"

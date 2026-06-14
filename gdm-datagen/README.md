# gdm-datagen — LDBC SNB Data Generator

Independent module for generating LDBC SNB benchmark data.

## Usage

### Standalone (no gdm-bench required)

```bash
bash gdm-datagen.sh --scale 1 --output ./data/ldbc-sf1
```

### As Python module

```bash
python -m gdm_datagen --scale 0.1 --output ./out --vid int
```

### Via gdm-bench CLI

```bash
python3 run.py data --scale 1 --output ./data/ldbc-sf1
```

## Prerequisites

- macOS: `brew install coreutils gnu-sed openjdk@8 maven`
- Linux: `apt install openjdk-8-jdk maven`

## Output

Standard LDBC CSV directory with `_header.csv` files for each data file.

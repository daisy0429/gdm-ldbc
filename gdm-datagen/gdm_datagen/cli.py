# -*- coding: utf-8 -*-
"""gdm_datagen CLI — standalone entry point."""

import argparse
import sys
import os

from gdm_datagen.generate import generate_data
from gdm_datagen.split import split_data


def main():
    parser = argparse.ArgumentParser(description="LDBC SNB Data Generator")
    parser.add_argument("--scale", type=str, default="1", help="Scale factor")
    parser.add_argument(
        "--output", type=str, default="./output", help="Output directory"
    )
    parser.add_argument(
        "--vid", type=str, default="int", choices=["int", "string"], help="VID type"
    )
    parser.add_argument(
        "--only-generate", action="store_true", help="Only generate, skip split"
    )
    parser.add_argument(
        "--only-split", action="store_true", help="Only split existing data"
    )
    args = parser.parse_args()

    if args.only_split:
        split_data(args.output)
    elif args.only_generate:
        generate_data(args.scale, args.output)
    else:
        generate_data(args.scale, args.output)
        split_data(args.output)


if __name__ == "__main__":
    main()

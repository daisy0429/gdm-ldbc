# -*- coding: utf-8 -*-
"""split.py — CSV header split utility."""

import os
import subprocess
import sys


def split_data(data_dir):
    """Split CSV headers into separate _header.csv files."""
    script_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    result = subprocess.run(
        ["bash", os.path.join(script_dir, "scripts", "split-data.sh")],
        cwd=script_dir,
    )
    if result.returncode != 0:
        sys.exit(result.returncode)
    print("Data split complete.")

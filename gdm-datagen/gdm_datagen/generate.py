# -*- coding: utf-8 -*-
"""generate.py — Wrap LDBC SNB datagen Hadoop/Spark invocation."""

import os
import subprocess
import sys


def generate_data(scale_factor, output_dir):
    """Generate LDBC SNB data using Hadoop datagen."""
    script_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = os.environ.copy()
    env["scaleFactor"] = str(scale_factor)

    result = subprocess.run(
        ["bash", os.path.join(script_dir, "scripts", "generate-data.sh")],
        env=env,
        cwd=script_dir,
    )
    if result.returncode != 0:
        sys.exit(result.returncode)
    print(f"Data generated. Output: {output_dir}")

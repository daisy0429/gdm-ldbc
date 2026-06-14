#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""prepare_ldbc_sf01.py -- 将 LDBC datagen 原始数据切分为 gdm-bench 可用格式

将 ldbc_snb_datagen_hadoop 输出的 _0_0.csv 文件切分为:
  - {name}.csv          数据文件 (不含 header)
  - {name}_header.csv   header 文件 (header + 第一行数据, 用于类型推断)

用法:
  python scripts/prepare_ldbc_sf01.py
  python scripts/prepare_ldbc_sf01.py --source /path/to/raw/data
  python scripts/prepare_ldbc_sf01.py --output /path/to/output
"""

import argparse
import shutil
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
PROJECT_ROOT = SCRIPT_DIR.parent

# 默认源数据目录
DEFAULT_SOURCE = PROJECT_ROOT.parent / "ldbc_snb_datagen_hadoop" / "test_data_bk" / "social_network"
# 默认输出目录
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "ldbc-sf0.1" / "social_network"

# 跳过的文件 (不需要导入)
SKIP_FILES = [
    "person_email_emailaddress",
    "person_speaks_language",
]


def split_csv(src_file: Path, dst_dir: Path) -> bool:
    """将一个 _0_0.csv 文件切分为 data + header 两个文件。

    输出格式:
      - {name}.csv:         header 行 + 数据行 (gdm-admin 导入用, header=true)
      - {name}_header.csv:  header 行 + 第一行数据 (parser 类型推断用)
    """
    filename = src_file.name
    # 去掉 _0_0.csv 后缀
    base_name = filename.replace("_0_0.csv", "")

    # 检查是否需要跳过
    for skip in SKIP_FILES:
        if base_name == skip or base_name.startswith(skip):
            return False

    dst_data = dst_dir / f"{base_name}.csv"
    dst_header = dst_dir / f"{base_name}_header.csv"

    with open(src_file, "r", encoding="utf-8") as f:
        lines = f.readlines()

    if len(lines) < 2:
        print(f"  跳过 (数据不足): {filename}")
        return False

    header_line = lines[0]
    first_data_line = lines[1]

    # 写入 header 文件 (header + 第一行数据, 用于类型推断)
    with open(dst_header, "w", encoding="utf-8") as f:
        f.write(header_line)
        f.write(first_data_line)

    # 写入数据文件 (header + 所有数据行, gdm-admin 需要 header=true)
    with open(dst_data, "w", encoding="utf-8") as f:
        f.write(header_line)
        f.writelines(lines[1:])

    data_rows = len(lines) - 1
    return True


def main():
    parser = argparse.ArgumentParser(description="LDBC SF0.1 数据切分")
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE,
        help=f"原始数据目录 (默认: {DEFAULT_SOURCE})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"输出目录 (默认: {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="清理输出目录后重新生成",
    )
    args = parser.parse_args()

    source = args.source
    output = args.output

    print("=" * 60)
    print("  LDBC SF0.1 数据切分")
    print("=" * 60)
    print(f"  源数据目录 : {source}")
    print(f"  输出目录   : {output}")

    # 检查源目录
    if not source.exists():
        print(f"  错误: 源数据目录不存在: {source}")
        return 1

    # 清理/创建输出目录
    if args.clean and output.exists():
        print(f"  清理输出目录: {output}")
        shutil.rmtree(output)

    total_files = 0
    total_rows = 0

    for subdir in ["static", "dynamic"]:
        src_dir = source / subdir
        dst_dir = output / subdir

        if not src_dir.exists():
            print(f"  跳过不存在的子目录: {src_dir}")
            continue

        dst_dir.mkdir(parents=True, exist_ok=True)

        print(f"\n  处理 {subdir}/ ...")
        csv_files = sorted(src_dir.glob("*_0_0.csv"))

        for csv_file in csv_files:
            if split_csv(csv_file, dst_dir):
                # 统计数据行数
                base_name = csv_file.name.replace("_0_0.csv", "")
                data_file = dst_dir / f"{base_name}.csv"
                with open(data_file, "r", encoding="utf-8") as f:
                    rows = sum(1 for line in f if line.strip())
                total_rows += rows
                total_files += 1
                print(f"    {base_name:45s} {rows:>10,d} rows")

    print(f"\n  总计: {total_files} 个文件, {total_rows:,d} 行数据")
    print(f"  输出目录: {output}")
    print("=" * 60)

    return 0


if __name__ == "__main__":
    sys.exit(main())

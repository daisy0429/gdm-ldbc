#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""import_ldbc_sf01_local.py -- LDBC SF0.1 本地自动化导入脚本

完整流程:
  1. 健康检查 (Bolt + HTTP)
  2. 统计 CSV 数据行数 (预期值)
  3. 创建 Space 和 Graph (Cypher)
  4. 生成 manifest.toml
  5. 执行 gdm-admin bulk 导入
  6. 验证导入数据量
  7. 输出汇总报告

用法:
  python scripts/import_ldbc_sf01_local.py
  python scripts/import_ldbc_sf01_local.py --dry-run
  python scripts/import_ldbc_sf01_local.py --skip-import    # 仅验证已有数据
  python scripts/import_ldbc_sf01_local.py --cleanup         # 导入前清理已有 graph

环境变量 (可选):
  GDM_HOST          GDM 地址        默认 127.0.0.1
  GDM_PORT_BOLT     Bolt 端口       默认 7690
  GDM_PORT_HTTP     HTTP 端口       默认 9095
  GDM_PORT_GRPC     gRPC 端口       默认 9830
  GDM_USER          用户名          默认 admin
  GDM_PASSWORD      密码            默认 admin123
  GDM_SPACE         Space 名称      默认 default
  GDM_GRAPH         Graph 名称      默认 ldbc_snb
"""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

# 项目路径
SCRIPT_DIR = Path(__file__).parent
PROJECT_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(PROJECT_ROOT))

# ============================================================================
# 配置
# ============================================================================

GDM_HOST = os.environ.get("GDM_HOST", "127.0.0.1")
GDM_PORT_BOLT = int(os.environ.get("GDM_PORT_BOLT", "7690"))
GDM_PORT_HTTP = int(os.environ.get("GDM_PORT_HTTP", "9095"))
GDM_PORT_GRPC = int(os.environ.get("GDM_PORT_GRPC", "9830"))
GDM_USER = os.environ.get("GDM_USER", "admin")
GDM_PASSWORD = os.environ.get("GDM_PASSWORD", "admin123")
GDM_SPACE = os.environ.get("GDM_SPACE", "default")
GDM_GRAPH = os.environ.get("GDM_GRAPH", "ldbc_snb")

GDM_ADMIN_BIN = str(PROJECT_ROOT / "tools" / "gdm-admin")
DATA_DIR = PROJECT_ROOT / "data" / "ldbc-sf0.1" / "social_network"
MANIFEST_OUTPUT = PROJECT_ROOT / "output" / "manifest_ldbc_sf01.toml"
ERRORS_OUTPUT = PROJECT_ROOT / "output" / "import_errors.jsonl"

# LDBC SF0.1 预期数据量 (CSV 数据行数, 不含 header)
# 通过 wc -l 统计后减去 header 行
EXPECTED_NODES = {
    "Person": None,
    "Comment": None,
    "Post": None,
    "Forum": None,
    "Place": None,
    "Organisation": None,
    "Tag": None,
    "TagClass": None,
}

EXPECTED_EDGES = {
    "KNOWS": None,
    "HAS_CREATOR": None,
    "REPLY_OF": None,
    "CONTAINER_OF": None,
    "HAS_MEMBER": None,
    "HAS_MODERATOR": None,
    "HAS_TAG": None,
    "HAS_INTEREST": None,
    "HAS_TYPE": None,
    "IS_LOCATED_IN": None,
    "IS_PART_OF": None,
    "IS_SUBCLASS_OF": None,
    "LIKES": None,
    "STUDY_AT": None,
    "WORK_AT": None,
}

# 顶点 CSV 文件映射: label -> (子目录, 文件名)
VERTEX_FILES = {
    "Place": ("static", "place.csv"),
    "Organisation": ("static", "organisation.csv"),
    "TagClass": ("static", "tagclass.csv"),
    "Tag": ("static", "tag.csv"),
    "Person": ("dynamic", "person.csv"),
    "Forum": ("dynamic", "forum.csv"),
    "Post": ("dynamic", "post.csv"),
    "Comment": ("dynamic", "comment.csv"),
}

# 边 CSV 文件映射: (label, 子目录, 文件名, src_label, dst_label, columns, src_index, dst_index)
EDGE_FILES = [
    # static edges
    ("IS_PART_OF", "static", "place_isPartOf_place.csv", "Place", "Place", ["src", "dst"], 0, 1),
    ("IS_LOCATED_IN", "static", "organisation_isLocatedIn_place.csv", "Organisation", "Place", ["src", "dst"], 0, 1),
    ("IS_SUBCLASS_OF", "static", "tagclass_isSubclassOf_tagclass.csv", "TagClass", "TagClass", ["src", "dst"], 0, 1),
    ("HAS_TYPE", "static", "tag_hasType_tagclass.csv", "Tag", "TagClass", ["src", "dst"], 0, 1),
    # dynamic edges
    ("KNOWS", "dynamic", "person_knows_person.csv", "Person", "Person", ["src", "dst", "creationDate"], 0, 1),
    ("IS_LOCATED_IN", "dynamic", "person_isLocatedIn_place.csv", "Person", "Place", ["src", "dst"], 0, 1),
    ("STUDY_AT", "dynamic", "person_studyAt_organisation.csv", "Person", "Organisation", ["src", "classYear", "dst"], 0, 2),
    ("WORK_AT", "dynamic", "person_workAt_organisation.csv", "Person", "Organisation", ["src", "workFrom", "dst"], 0, 2),
    ("HAS_INTEREST", "dynamic", "person_hasInterest_tag.csv", "Person", "Tag", ["src", "dst"], 0, 1),
    ("LIKES", "dynamic", "person_likes_post.csv", "Person", "Post", ["src", "dst", "creationDate"], 0, 1),
    ("LIKES", "dynamic", "person_likes_comment.csv", "Person", "Comment", ["src", "dst", "creationDate"], 0, 1),
    ("HAS_MEMBER", "dynamic", "forum_hasMember_person.csv", "Forum", "Person", ["src", "dst", "joinDate"], 0, 1),
    ("HAS_MODERATOR", "dynamic", "forum_hasModerator_person.csv", "Forum", "Person", ["src", "dst"], 0, 1),
    ("HAS_TAG", "dynamic", "forum_hasTag_tag.csv", "Forum", "Tag", ["src", "dst"], 0, 1),
    ("CONTAINER_OF", "dynamic", "forum_containerOf_post.csv", "Forum", "Post", ["src", "dst"], 0, 1),
    ("HAS_CREATOR", "dynamic", "post_hasCreator_person.csv", "Post", "Person", ["src", "dst"], 0, 1),
    ("IS_LOCATED_IN", "dynamic", "post_isLocatedIn_place.csv", "Post", "Place", ["src", "dst"], 0, 1),
    ("HAS_TAG", "dynamic", "post_hasTag_tag.csv", "Post", "Tag", ["src", "dst"], 0, 1),
    ("HAS_CREATOR", "dynamic", "comment_hasCreator_person.csv", "Comment", "Person", ["src", "dst"], 0, 1),
    ("IS_LOCATED_IN", "dynamic", "comment_isLocatedIn_place.csv", "Comment", "Place", ["src", "dst"], 0, 1),
    ("REPLY_OF", "dynamic", "comment_replyOf_post.csv", "Comment", "Post", ["src", "dst"], 0, 1),
    ("REPLY_OF", "dynamic", "comment_replyOf_comment.csv", "Comment", "Comment", ["src", "dst"], 0, 1),
    ("HAS_TAG", "dynamic", "comment_hasTag_tag.csv", "Comment", "Tag", ["src", "dst"], 0, 1),
]


# ============================================================================
# 输出工具
# ============================================================================

def green(text):
    return f"\033[92m{text}\033[0m"

def red(text):
    return f"\033[91m{text}\033[0m"

def yellow(text):
    return f"\033[93m{text}\033[0m"

def blue(text):
    return f"\033[94m{text}\033[0m"

def sep():
    print("=" * 60)

def step_header(title):
    print()
    sep()
    print(blue(title))
    sep()


# ============================================================================
# 步骤 1: 健康检查
# ============================================================================

def step1_health_check():
    """检查 GDM 服务的 Bolt 和 HTTP 端口连通性。"""
    step_header("步骤 1: 健康检查")

    errors = 0

    # 检查 Bolt 端口
    print(f"  检查 Bolt 端口 {GDM_HOST}:{GDM_PORT_BOLT} ...", end=" ")
    try:
        r = subprocess.run(
            ["nc", "-z", GDM_HOST, str(GDM_PORT_BOLT)],
            capture_output=True, timeout=5,
        )
        if r.returncode == 0:
            print(green("OK"))
        else:
            print(red("FAIL"))
            errors += 1
    except Exception as e:
        print(red(f"FAIL ({e})"))
        errors += 1

    # 检查 HTTP /ready
    print(f"  检查 HTTP /ready {GDM_HOST}:{GDM_PORT_HTTP} ...", end=" ")
    try:
        r = subprocess.run(
            ["curl", "-fsS", "-o", "/dev/null", "-w", "%{http_code}",
             f"http://{GDM_HOST}:{GDM_PORT_HTTP}/ready"],
            capture_output=True, timeout=5,
        )
        if r.returncode == 0:
            print(green("OK"))
        else:
            print(red("FAIL"))
            errors += 1
    except Exception as e:
        print(red(f"FAIL ({e})"))
        errors += 1

    # 检查 HTTP /live
    print(f"  检查 HTTP /live {GDM_HOST}:{GDM_PORT_HTTP} ...", end=" ")
    try:
        r = subprocess.run(
            ["curl", "-fsS", "-o", "/dev/null", "-w", "%{http_code}",
             f"http://{GDM_HOST}:{GDM_PORT_HTTP}/live"],
            capture_output=True, timeout=5,
        )
        if r.returncode == 0:
            print(green("OK"))
        else:
            print(red("FAIL"))
            errors += 1
    except Exception as e:
        print(red(f"FAIL ({e})"))
        errors += 1

    # 检查 gRPC 端口
    print(f"  检查 gRPC 端口 {GDM_HOST}:{GDM_PORT_GRPC} ...", end=" ")
    try:
        r = subprocess.run(
            ["nc", "-z", GDM_HOST, str(GDM_PORT_GRPC)],
            capture_output=True, timeout=5,
        )
        if r.returncode == 0:
            print(green("OK"))
        else:
            print(red("FAIL"))
            errors += 1
    except Exception as e:
        print(red(f"FAIL ({e})"))
        errors += 1

    if errors > 0:
        print(red(f"\n  健康检查失败, {errors} 项异常"))
        return False

    print(green("\n  健康检查全部通过"))
    return True


# ============================================================================
# 步骤 2: 统计 CSV 数据行数
# ============================================================================

def count_csv_data_rows(csv_path):
    """统计 CSV 文件的数据行数 (总行数 - 1 行 header), 流式读取以支持大文件。"""
    p = Path(csv_path)
    if not p.exists():
        return 0
    count = 0
    with open(p, "r", encoding="utf-8") as f:
        # 跳过 header 行
        header = f.readline()
        if not header:
            return 0
        for line in f:
            if line.strip():
                count += 1
    return count


def step2_count_csv():
    """统计所有 CSV 文件的数据行数, 作为导入后的验证基准。"""
    step_header("步骤 2: 统计 CSV 数据行数")

    if not DATA_DIR.exists():
        print(red(f"  数据目录不存在: {DATA_DIR}"))
        return False

    total_nodes = 0
    print("\n  -- 顶点 --")
    for label, (subdir, filename) in VERTEX_FILES.items():
        csv_path = DATA_DIR / subdir / filename
        cnt = count_csv_data_rows(csv_path)
        EXPECTED_NODES[label] = cnt
        total_nodes += cnt
        print(f"  {label:15s}: {cnt:>8d}  ({filename})")

    print(f"  {'总计':15s}: {total_nodes:>8d}")

    total_edges = 0
    print("\n  -- 关系 --")
    # 按 label 汇总
    edge_counts = {}
    for label, subdir, filename, _, _, _, _, _ in EDGE_FILES:
        csv_path = DATA_DIR / subdir / filename
        cnt = count_csv_data_rows(csv_path)
        edge_counts[label] = edge_counts.get(label, 0) + cnt

    for label, cnt in edge_counts.items():
        EXPECTED_EDGES[label] = cnt
        total_edges += cnt
        print(f"  {label:15s}: {cnt:>8d}")

    print(f"  {'总计':15s}: {total_edges:>8d}")

    print(green(f"\n  CSV 数据统计完成: {total_nodes} 节点, {total_edges} 关系"))
    return True


# ============================================================================
# 步骤 3: 创建 Space 和 Graph
# ============================================================================

def step3_create_space_graph(cleanup=False):
    """通过 Bolt 协议创建 Space。Graph 由 gdm-admin import 自动创建, 无需手动创建。"""
    step_header("步骤 3: 创建 Space")

    try:
        from neo4j import GraphDatabase
    except ImportError:
        print(red("  neo4j 驱动未安装, 请执行: pip install neo4j"))
        return False

    uri = f"bolt://{GDM_HOST}:{GDM_PORT_BOLT}"
    print(f"  连接: {uri}")

    driver = GraphDatabase.driver(uri, auth=(GDM_USER, GDM_PASSWORD))
    try:
        with driver.session() as session:
            # 如果需要清理, 先删除已有 graph
            if cleanup:
                print(f"\n  尝试删除已有 graph: {GDM_GRAPH}")
                try:
                    session.run(f"DROP GRAPH {GDM_GRAPH} IF EXISTS")
                    print(yellow("  Graph 已删除"))
                    time.sleep(2)
                except Exception as e:
                    print(yellow(f"  删除 Graph 返回: {e}"))

                # 同时清理 space.graph 格式
                try:
                    session.run(f"DROP GRAPH {GDM_SPACE}.{GDM_GRAPH} IF EXISTS")
                    time.sleep(1)
                except Exception:
                    pass

            # 创建 Space
            print(f"\n  创建 Space: {GDM_SPACE}")
            try:
                session.run(
                    f"CREATE SPACE {GDM_SPACE} (shard_count=3, replication_factor=1)"
                )
                print(green("  Space 创建成功"))
            except Exception as e:
                err_msg = str(e).lower()
                if "already exists" in err_msg or "duplicate" in err_msg:
                    print(yellow("  Space 已存在, 跳过"))
                else:
                    print(yellow(f"  Space 创建返回: {e}"))

        # 等待元数据同步
        print("\n  等待 2 秒让元数据同步...")
        print("  (Graph 将在 gdm-admin import 时自动创建)")
        time.sleep(2)
        return True

    except Exception as e:
        print(red(f"  创建 Space 失败: {e}"))
        return False
    finally:
        driver.close()


# ============================================================================
# 步骤 4: 生成 manifest.toml
# ============================================================================

def generate_manifest():
    """生成适用于本地数据目录的 manifest.toml。"""
    MANIFEST_OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    lines = []
    lines.append(f'space = "{GDM_SPACE}"')
    lines.append(f'graph = "{GDM_GRAPH}"')
    lines.append("")
    lines.append('format = "csv"')
    lines.append('delimiter = "|"')
    lines.append("header = true")
    lines.append('charset = "utf8"')
    lines.append("")

    # 顶点
    lines.append("# === 顶点 ===")
    lines.append("")
    for label, (subdir, filename) in VERTEX_FILES.items():
        abs_path = str(DATA_DIR / subdir / filename)
        lines.append("[[vertices]]")
        lines.append(f'path = "{abs_path}"')
        lines.append(f'label = "{label}"')
        lines.append('id = ["id"]')
        lines.append('properties = "*"')
        lines.append("")

    # 边
    lines.append("# === 关系 ===")
    lines.append("")
    for label, subdir, filename, src_label, dst_label, columns, src_idx, dst_idx in EDGE_FILES:
        abs_path = str(DATA_DIR / subdir / filename)
        cols_str = ", ".join(f'"{c}"' for c in columns)
        lines.append("[[edges]]")
        lines.append(f'path = "{abs_path}"')
        lines.append(f'label = "{label}"')
        lines.append(f"columns = [{cols_str}]")
        lines.append(
            f'src = {{ label = "{src_label}", id = [{{ index = {src_idx}, name = "id" }}] }}'
        )
        lines.append(
            f'dst = {{ label = "{dst_label}", id = [{{ index = {dst_idx}, name = "id" }}] }}'
        )
        lines.append('properties = "*"')
        lines.append("")

    manifest_content = "\n".join(lines)
    MANIFEST_OUTPUT.write_text(manifest_content, encoding="utf-8")
    print(f"  Manifest 已生成: {MANIFEST_OUTPUT}")
    return str(MANIFEST_OUTPUT)


def step4_generate_manifest():
    """生成导入所需的 manifest.toml 文件。"""
    step_header("步骤 4: 生成 manifest.toml")
    path = generate_manifest()
    print(f"  数据目录: {DATA_DIR}")
    print(f"  Space: {GDM_SPACE}, Graph: {GDM_GRAPH}")
    return path


# ============================================================================
# 步骤 5: 执行 gdm-admin 导入
# ============================================================================

def step5_run_import(manifest_path):
    """通过 gdm-admin 执行 bulk 数据导入。"""
    step_header("步骤 5: 执行 gdm-admin bulk 导入")

    if not Path(GDM_ADMIN_BIN).exists():
        print(red(f"  gdm-admin 不存在: {GDM_ADMIN_BIN}"))
        return False

    cmd = [
        GDM_ADMIN_BIN,
        "-H", GDM_HOST,
        "-P", str(GDM_PORT_GRPC),
        "-u", GDM_USER,
        "-p", GDM_PASSWORD,
        "import",
        "--manifest", manifest_path,
        "--space", GDM_SPACE,
        "--graph", GDM_GRAPH,
        "--bulk",
        "--bulk-allow-spill", "true",
        "--validate",
        "--errors-out", str(ERRORS_OUTPUT),
        "--wait-cluster-ready", "2m",
    ]

    print(f"  命令: {' '.join(cmd)}")
    print(f"\n  开始导入 (这可能需要几分钟)...")
    print("  " + "-" * 56)

    start_time = time.time()
    try:
        result = subprocess.run(cmd, capture_output=False)
        elapsed = time.time() - start_time

        if result.returncode == 0:
            print(green(f"\n  导入成功, 耗时 {elapsed:.1f}s"))
            return True
        else:
            print(red(f"\n  导入失败 (exit code: {result.returncode}), 耗时 {elapsed:.1f}s"))
            if ERRORS_OUTPUT.exists():
                err_content = ERRORS_OUTPUT.read_text(encoding="utf-8")
                if err_content.strip():
                    print(red(f"  错误日志: {ERRORS_OUTPUT}"))
                    # 打印前 10 行错误
                    for i, line in enumerate(err_content.strip().split("\n")[:10]):
                        print(f"    {line}")
            return False

    except Exception as e:
        elapsed = time.time() - start_time
        print(red(f"\n  导入异常: {e}, 耗时 {elapsed:.1f}s"))
        return False


# ============================================================================
# 步骤 6: 验证导入数据
# ============================================================================

def step6_verify():
    """通过 Bolt 协议查询验证导入数据的数量是否与 CSV 一致。"""
    step_header("步骤 6: 验证导入数据")

    try:
        from neo4j import GraphDatabase
    except ImportError:
        print(red("  neo4j 驱动未安装"))
        return False

    uri = f"bolt://{GDM_HOST}:{GDM_PORT_BOLT}"
    print(f"  连接: {uri}")
    print(f"  查询 database: {GDM_GRAPH}")

    driver = GraphDatabase.driver(uri, auth=(GDM_USER, GDM_PASSWORD))
    ok_count = 0
    fail_count = 0

    try:
        with driver.session(database=GDM_GRAPH) as session:
            # 验证节点
            print("\n  -- 顶点验证 --")
            print(f"  {'Label':15s} {'预期':>8s} {'实际':>8s} {'结果':>6s}")
            print("  " + "-" * 45)

            total_expected_nodes = 0
            total_actual_nodes = 0

            for label, expected in EXPECTED_NODES.items():
                if expected is None:
                    continue
                try:
                    r = session.run(
                        f"MATCH (n:{label}) RETURN count(n) AS cnt"
                    )
                    actual = r.single()["cnt"]
                except Exception as e:
                    actual = -1
                    print(f"  查询 {label} 失败: {e}")

                total_expected_nodes += expected
                total_actual_nodes += actual if actual >= 0 else 0

                if actual == expected:
                    status = green("OK")
                    ok_count += 1
                elif actual == 0:
                    status = red("EMPTY")
                    fail_count += 1
                else:
                    status = red(f"MISMATCH")
                    fail_count += 1

                print(f"  {label:15s} {expected:>8d} {actual:>8d} {status}")

            print("  " + "-" * 45)
            node_match = "OK" if total_actual_nodes == total_expected_nodes else "MISMATCH"
            node_status = green(node_match) if node_match == "OK" else red(node_match)
            print(f"  {'节点总计':15s} {total_expected_nodes:>8d} {total_actual_nodes:>8d} {node_status}")

            # 验证关系
            print("\n  -- 关系验证 --")
            print(f"  {'Label':15s} {'预期':>8s} {'实际':>8s} {'结果':>6s}")
            print("  " + "-" * 45)

            total_expected_edges = 0
            total_actual_edges = 0

            for label, expected in EXPECTED_EDGES.items():
                if expected is None:
                    continue
                try:
                    r = session.run(
                        f"MATCH ()-[r:{label}]->() RETURN count(r) AS cnt"
                    )
                    actual = r.single()["cnt"]
                except Exception as e:
                    actual = -1
                    print(f"  查询 {label} 失败: {e}")

                total_expected_edges += expected
                total_actual_edges += actual if actual >= 0 else 0

                if actual == expected:
                    status = green("OK")
                    ok_count += 1
                elif actual == 0:
                    status = red("EMPTY")
                    fail_count += 1
                else:
                    status = red("MISMATCH")
                    fail_count += 1

                print(f"  {label:15s} {expected:>8d} {actual:>8d} {status}")

            print("  " + "-" * 45)
            edge_match = "OK" if total_actual_edges == total_expected_edges else "MISMATCH"
            edge_status = green(edge_match) if edge_match == "OK" else red(edge_match)
            print(f"  {'关系总计':15s} {total_expected_edges:>8d} {total_actual_edges:>8d} {edge_status}")

            # 样本数据
            print("\n  -- 样本数据 --")
            try:
                r = session.run(
                    "MATCH (n:Person) RETURN n.id AS id, n.firstName AS fn, n.lastName AS ln LIMIT 3"
                )
                for rec in r:
                    d = dict(rec)
                    print(f"    Person: id={d.get('id')}, name={d.get('fn')} {d.get('ln')}")
            except Exception as e:
                print(f"  样本查询失败: {e}")

    except Exception as e:
        print(red(f"\n  验证连接失败: {e}"))
        return False
    finally:
        driver.close()

    # 汇总
    print(f"\n  验证结果: {ok_count} 项通过, {fail_count} 项失败")
    if fail_count == 0:
        print(green("  数据验证全部通过"))
        return True
    else:
        print(red("  存在数据不一致, 请检查导入日志"))
        return False


# ============================================================================
# 主流程
# ============================================================================

def main():
    parser = argparse.ArgumentParser(description="LDBC SF0.1 本地自动化导入")
    parser.add_argument("--dry-run", action="store_true", help="仅验证配置, 不执行导入")
    parser.add_argument("--skip-import", action="store_true", help="跳过导入, 仅验证已有数据")
    parser.add_argument("--cleanup", action="store_true", help="导入前删除已有 graph")
    args = parser.parse_args()

    sep()
    print(blue("  LDBC SNB SF0.1 本地数据导入"))
    sep()
    print(f"  GDM 地址 : bolt://{GDM_HOST}:{GDM_PORT_BOLT}")
    print(f"  gRPC 地址 : {GDM_HOST}:{GDM_PORT_GRPC}")
    print(f"  HTTP 地址 : {GDM_HOST}:{GDM_PORT_HTTP}")
    print(f"  Space    : {GDM_SPACE}")
    print(f"  Graph    : {GDM_GRAPH}")
    print(f"  数据目录  : {DATA_DIR}")
    print(f"  gdm-admin: {GDM_ADMIN_BIN}")
    if args.dry_run:
        print(yellow("  模式: dry-run (仅验证)"))
    if args.skip_import:
        print(yellow("  模式: skip-import (仅验证已有数据)"))
    if args.cleanup:
        print(yellow("  模式: cleanup (导入前清理 graph)"))

    # 步骤 1: 健康检查
    if not step1_health_check():
        print(red("\n导入中止: 健康检查失败"))
        return 1

    # 步骤 2: 统计 CSV 行数
    if not step2_count_csv():
        print(red("\n导入中止: CSV 数据统计失败"))
        return 1

    if args.dry_run:
        print(blue("\n  dry-run 模式, 跳过实际导入"))
        # 生成 manifest 供检查
        step4_generate_manifest()
        return 0

    # 步骤 3: 创建 Space 和 Graph
    if not args.skip_import:
        if not step3_create_space_graph(cleanup=args.cleanup):
            print(red("\n导入中止: Space/Graph 创建失败"))
            return 1

    # 步骤 4: 生成 manifest
    if not args.skip_import:
        manifest_path = step4_generate_manifest()
        if not manifest_path:
            print(red("\n导入中止: manifest 生成失败"))
            return 1

    # 步骤 5: 执行导入
    if not args.skip_import:
        if not step5_run_import(manifest_path):
            print(red("\n导入失败"))
            return 1

    # 步骤 6: 验证数据
    if not step6_verify():
        print(red("\n数据验证未通过"))
        return 1

    # 最终汇总
    step_header("导入完成")
    print(green("  LDBC SF0.1 数据已成功导入"))
    print(f"  Space: {GDM_SPACE}, Graph: {GDM_GRAPH}")
    print(f"  Bolt URI: bolt://{GDM_HOST}:{GDM_PORT_BOLT}")
    print(f"  后续可使用以下命令进行性能测试:")
    print(f"    python run.py stress run")
    sep()

    return 0


if __name__ == "__main__":
    sys.exit(main())

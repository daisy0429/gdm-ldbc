#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
smoke_test_import.py — 数据导入冒烟测试（分布式三节点）

测试步骤：
1. 检查三节点健康状态（HTTP /ready, /live, /metrics）
2. 通过 gdm-admin 创建 space 和 graph（使用 gRPC 端口 9800）
3. 生成最小测试数据集（少量节点和边）
4. 生成 manifest 并执行 bulk import
5. 通过 Bolt 协议查询验证数据已导入
6. 清理测试数据（可选）

节点配置：
  节点 1: addr=9800, transport=9801, Bolt=7691, REST=8091, Metrics=9081
  节点 2: addr=9810, transport=9811, Bolt=7692, REST=8092, Metrics=9082
  节点 3: addr=9820, transport=9821, Bolt=7693, REST=8093, Metrics=9083
"""

import os
import sys
import subprocess
import tempfile
import time
from pathlib import Path

# 将 gdm-bench 加入路径
SCRIPT_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPT_DIR.parent))

from gdm_bench.controller import GDMController, HealthController
from gdm_bench import setting

# =============================================================================
# 配置
# =============================================================================

HOST = "10.86.11.245"
NODES = [
    {"admin_port": 9800, "bolt_port": 7691, "rest_port": 8091, "name": "node1"},
    {"admin_port": 9810, "bolt_port": 7692, "rest_port": 8092, "name": "node2"},
    {"admin_port": 9820, "bolt_port": 7693, "rest_port": 8093, "name": "node3"},
]

USER = "admin"
PASSWORD = "admin123"
SPACE = "smoke_test_space"
GRAPH = "smoke_test_graph"
GDM_ADMIN_BIN = "/Users/dpp/*project/newdb/cyphertck/gdm-tck/plugin/gdm-admin"

# 测试数据目录（临时）
TEST_DATA_DIR = SCRIPT_DIR / "smoke_test_data"

# =============================================================================
# 颜色输出
# =============================================================================

def green(text):
    return f"\033[92m{text}\033[0m"

def red(text):
    return f"\033[91m{text}\033[0m"

def yellow(text):
    return f"\033[93m{text}\033[0m"

def blue(text):
    return f"\033[94m{text}\033[0m"

# =============================================================================
# 步骤 1: 健康检查
# =============================================================================

def check_node_health(node):
    """检查单个节点的端口连通性（Bolt + gRPC Admin）。"""
    name = node["name"]
    rest_port = node["rest_port"]
    errors = 0

    print(blue(f"\n>>> 检查 {name}"))

    # 检查 gRPC Admin 端口
    try:
        result = subprocess.run(
            ["nc", "-z", HOST, str(node["admin_port"])],
            capture_output=True,
            timeout=5,
        )
        if result.returncode == 0:
            print(f"  [{name}] gRPC Admin:{node['admin_port']} ... {green('OK')}")
        else:
            print(f"  [{name}] gRPC Admin:{node['admin_port']} ... {red('FAIL')}")
            errors += 1
    except Exception as e:
        print(f"  [{name}] gRPC Admin:{node['admin_port']} ... {red('FAIL')} ({e})")
        errors += 1

    # 检查 Bolt 端口
    try:
        result = subprocess.run(
            ["nc", "-z", HOST, str(node["bolt_port"])],
            capture_output=True,
            timeout=5,
        )
        if result.returncode == 0:
            print(f"  [{name}] Bolt:{node['bolt_port']} ... {green('OK')}")
        else:
            print(f"  [{name}] Bolt:{node['bolt_port']} ... {red('FAIL')}")
            errors += 1
    except Exception as e:
        print(f"  [{name}] Bolt:{node['bolt_port']} ... {red('FAIL')} ({e})")
        errors += 1

    # 尝试 REST（非关键，仅信息）
    for endpoint in ["ready", "live"]:
        url = f"http://{HOST}:{rest_port}/{endpoint}"
        try:
            result = subprocess.run(
                ["curl", "-fsS", "-o", "/dev/null", "-w", "%{http_code}", url],
                capture_output=True,
                timeout=5,
            )
            http_code = result.stdout.decode().strip()
            if result.returncode == 0:
                print(f"  [{name}] REST /{endpoint} ... {green('OK')} (HTTP {http_code})")
            else:
                print(f"  [{name}] REST /{endpoint} ... {yellow('SKIP')} (HTTP {http_code})")
        except Exception as e:
            print(f"  [{name}] REST /{endpoint} ... {yellow('SKIP')}")

    return errors == 0


def step1_health_check():
    print(blue("=" * 60))
    print(blue("步骤 1: 分布式节点健康检查"))
    print(blue("=" * 60))

    all_ok = True
    for node in NODES:
        if not check_node_health(node):
            all_ok = False

    if all_ok:
        print(green("\n✓ 所有节点健康检查通过"))
        return True
    else:
        print(red("\n✗ 部分节点健康检查失败"))
        return False

# =============================================================================
# 步骤 2: 创建 Space 和 Graph
# =============================================================================

def step2_create_space_graph():
    print(blue("\n" + "=" * 60))
    print(blue("步骤 2: 创建 Space 和 Graph"))
    print(blue("=" * 60))

    try:
        from neo4j import GraphDatabase
    except ImportError:
        print(yellow("neo4j driver 未安装，尝试安装..."))
        subprocess.run([sys.executable, "-m", "pip", "install", "neo4j"], check=True)
        from neo4j import GraphDatabase

    # 使用 Bolt 协议通过 Cypher 创建 space 和 graph
    # 分布式模式下使用 bolt:// 直连单个节点
    uri = f"bolt://{HOST}:7691"
    print(f"\n连接 GDM: {uri}")

    driver = GraphDatabase.driver(uri, auth=(USER, PASSWORD))

    try:
        with driver.session() as session:
            # 创建 Space
            print(f"\n创建 Space: {SPACE}")
            try:
                session.run(f"CREATE SPACE {SPACE} (shard_count=3, replication_factor=3)")
                print(green(f"  Space 创建成功"))
            except Exception as e:
                if "already exists" in str(e).lower() or "duplicate" in str(e).lower():
                    print(yellow(f"  Space 已存在，跳过"))
                else:
                    print(yellow(f"  Space 创建返回: {e}"))

            # 等待一下
            time.sleep(1)

            # 创建 Graph
            print(f"\n创建 Graph: {GRAPH}")
            try:
                session.run(f"CREATE GRAPH {SPACE}.{GRAPH}")
                print(green(f"  Graph 创建成功"))
            except Exception as e:
                if "already exists" in str(e).lower() or "duplicate" in str(e).lower():
                    print(yellow(f"  Graph 已存在，跳过"))
                else:
                    print(yellow(f"  Graph 创建返回: {e}"))

        # 等待元数据同步
        print("\n等待 3 秒让元数据在集群中同步...")
        time.sleep(3)
        return True

    except Exception as e:
        print(red(f"\n创建 Space/Graph 失败: {e}"))
        return False
    finally:
        driver.close()

# =============================================================================
# 步骤 3: 生成最小测试数据
# =============================================================================

def step3_generate_test_data():
    print(blue("\n" + "=" * 60))
    print(blue("步骤 3: 生成最小测试数据集"))
    print(blue("=" * 60))

    if TEST_DATA_DIR.exists():
        import shutil
        shutil.rmtree(TEST_DATA_DIR)
    TEST_DATA_DIR.mkdir(parents=True)

    # 创建 social_network/static 目录结构
    static_dir = TEST_DATA_DIR / "social_network" / "static"
    dynamic_dir = TEST_DATA_DIR / "social_network" / "dynamic"
    static_dir.mkdir(parents=True)
    dynamic_dir.mkdir(parents=True)

    # 生成 Person 顶点数据（static）
    person_csv = static_dir / "person.csv"
    person_header = static_dir / "person_header.csv"
    person_data = """id|firstName|lastName|gender|birthday|creationDate|locationIP|browserUsed
1|Alice|Smith|female|1985-01-01T00:00:00.000|2010-01-01T00:00:00.000|192.168.1.1|Chrome
2|Bob|Jones|male|1988-02-02T00:00:00.000|2010-01-01T00:00:00.000|192.168.1.2|Firefox
3|Carol|White|female|1990-03-03T00:00:00.000|2010-01-01T00:00:00.000|192.168.1.3|Safari
"""
    person_csv.write_text(person_data, encoding="utf-8")
    # header 文件需要包含 header 行 + 第一行数据（用于类型推断）
    person_header.write_text(person_data.split("\n")[0] + "\n" + person_data.split("\n")[1] + "\n", encoding="utf-8")
    print(f"  生成 Person 顶点: {person_csv} (3 条)")

    # 生成 City 顶点数据（static）
    city_csv = static_dir / "city.csv"
    city_header = static_dir / "city_header.csv"
    city_data = """id|name|url
100|New York|http://example.com/ny
200|Los Angeles|http://example.com/la
"""
    city_csv.write_text(city_data, encoding="utf-8")
    city_header.write_text(city_data.split("\n")[0] + "\n" + city_data.split("\n")[1] + "\n", encoding="utf-8")
    print(f"  生成 City 顶点: {city_csv} (2 条)")

    # 生成 KNOWS 边数据（dynamic）
    # 注意：边 CSV 只能包含 src.id, dst.id 两列（如果不需要属性）
    knows_csv = dynamic_dir / "person_knows_person.csv"
    knows_header = dynamic_dir / "person_knows_person_header.csv"
    knows_data = """person.id|person.id
1|2
2|3
"""
    knows_csv.write_text(knows_data, encoding="utf-8")
    knows_header.write_text(knows_data.split("\n")[0] + "\n" + knows_data.split("\n")[1] + "\n", encoding="utf-8")
    print(f"  生成 KNOWS 边: {knows_csv} (2 条)")

    # 生成 IS_LOCATED_IN 边数据（dynamic）
    # 注意：边 CSV 只能包含 src.id, dst.id 和属性列
    # 如果不需要属性，只保留 src.id 和 dst.id 两列
    located_csv = dynamic_dir / "person_isLocatedIn_city.csv"
    located_header = dynamic_dir / "person_isLocatedIn_city_header.csv"
    located_data = """person.id|city.id
1|100
2|200
3|100
"""
    located_csv.write_text(located_data, encoding="utf-8")
    located_header.write_text(located_data.split("\n")[0] + "\n" + located_data.split("\n")[1] + "\n", encoding="utf-8")
    print(f"  生成 IS_LOCATED_IN 边: {located_csv} (3 条)")

    print(green(f"\n✓ 测试数据生成完成，目录: {TEST_DATA_DIR}"))
    return True

# =============================================================================
# 步骤 4: 生成 Manifest 并导入
# =============================================================================

def step4_import_data():
    print(blue("\n" + "=" * 60))
    print(blue("步骤 4: 生成 Manifest 并执行数据导入"))
    print(blue("=" * 60))

    gc = GDMController(
        data_folder=str(TEST_DATA_DIR),
        host=HOST,
        port_admin=9800,
        user=USER,
        password=PASSWORD,
        space=SPACE,
        graph=GRAPH,
        gdm_admin_bin=GDM_ADMIN_BIN,
    )

    # 生成 manifest
    print("\n生成 manifest.toml...")
    manifest_path = gc.dump_manifest()
    print(f"  Manifest 路径: {manifest_path}")

    # 读取并打印 manifest 内容
    if Path(manifest_path).exists():
        content = Path(manifest_path).read_text(encoding="utf-8")
        print("\n--- Manifest 内容 ---")
        print(content)
        print("--- End Manifest ---")

    # 使用新版本的 gdm-admin import 命令
    # 分布式模式下使用非 bulk 导入（增量模式）
    print("\n执行 import...")
    cmd = [
        GDM_ADMIN_BIN,
        "-H", HOST,
        "-P", "9800",
        "-u", USER,
        "-p", PASSWORD,
        "import",
        "--manifest", manifest_path,
        "--space", SPACE,
        "--graph", GRAPH,
        "--validate",
        "--append",  # 允许导入到非空 graph
        "--wait-cluster-ready", "2m",
    ]
    
    print(f"Running: {' '.join(cmd)}")
    rc = subprocess.run(cmd).returncode
    
    if rc != 0:
        print(red(f"\n✗ 数据导入失败 (rc={rc})"))
        return False

    print(green("\n✓ 数据导入成功"))
    return True

# =============================================================================
# 步骤 5: 验证导入数据（通过 Bolt 查询）
# =============================================================================

def step5_verify_data():
    print(blue("\n" + "=" * 60))
    print(blue("步骤 5: 验证导入数据（Bolt 查询）"))
    print(blue("=" * 60))

    try:
        from neo4j import GraphDatabase
    except ImportError:
        print(yellow("neo4j driver 未安装，尝试安装..."))
        subprocess.run([sys.executable, "-m", "pip", "install", "neo4j"], check=True)
        from neo4j import GraphDatabase

    # 使用 bolt:// 直连模式（分布式环境下不使用路由）
    uri = f"bolt://{HOST}:7691"
    print(f"\n连接 GDM: {uri}")

    driver = GraphDatabase.driver(uri, auth=(USER, PASSWORD))

    try:
        with driver.session(database=f"{SPACE}.{GRAPH}") as session:
            # 查询 Person 数量
            result = session.run("MATCH (n:Person) RETURN count(n) AS cnt")
            person_count = result.single()["cnt"]
            print(f"  Person 节点数量: {person_count}")

            # 查询 City 数量
            result = session.run("MATCH (n:City) RETURN count(n) AS cnt")
            city_count = result.single()["cnt"]
            print(f"  City 节点数量: {city_count}")

            # 查询 KNOWS 边数量
            result = session.run("MATCH ()-[r:KNOWS]->() RETURN count(r) AS cnt")
            knows_count = result.single()["cnt"]
            print(f"  KNOWS 边数量: {knows_count}")

            # 查询 IS_LOCATED_IN 边数量
            result = session.run("MATCH ()-[r:IS_LOCATED_IN]->() RETURN count(r) AS cnt")
            located_count = result.single()["cnt"]
            print(f"  IS_LOCATED_IN 边数量: {located_count}")

            # 验证具体数据
            result = session.run("MATCH (n:Person {id: 1}) RETURN n.firstName AS name")
            record = result.single()
            if record and record["name"] == "Alice":
                print(f"  验证 Person id=1: {green('通过')} (firstName=Alice)")
            else:
                print(f"  验证 Person id=1: {red('失败')}")
                return False

            # 验证关系
            result = session.run(
                "MATCH (a:Person {id: 1})-[r:KNOWS]->(b:Person {id: 2}) RETURN b.firstName AS name"
            )
            record = result.single()
            if record and record["name"] == "Bob":
                print(f"  验证 KNOWS 关系 (1->2): {green('通过')}")
            else:
                print(f"  验证 KNOWS 关系 (1->2): {red('失败')}")
                return False

        print(green("\n✓ 数据验证通过"))
        return True

    except Exception as e:
        print(red(f"\n✗ 查询验证失败: {e}"))
        return False
    finally:
        driver.close()

# =============================================================================
# 步骤 6: 清理（可选）
# =============================================================================

def step6_cleanup():
    print(blue("\n" + "=" * 60))
    print(blue("步骤 6: 清理测试数据"))
    print(blue("=" * 60))

    if TEST_DATA_DIR.exists():
        import shutil
        shutil.rmtree(TEST_DATA_DIR)
        print(f"  删除测试数据目录: {TEST_DATA_DIR}")

    print(green("\n✓ 清理完成"))
    return True

# =============================================================================
# 主流程
# =============================================================================

def main():
    print(blue("=" * 60))
    print(blue("GDM 分布式数据导入冒烟测试"))
    print(blue("=" * 60))
    print(f"目标主机: {HOST}")
    print(f"节点: 9800/7691, 9810/7692, 9820/7693")
    print(f"Space: {SPACE}, Graph: {GRAPH}")

    # 步骤 1
    if not step1_health_check():
        print(red("\n冒烟测试失败: 健康检查未通过"))
        return 1

    # 步骤 2
    if not step2_create_space_graph():
        print(red("\n冒烟测试失败: Space/Graph 创建失败"))
        return 1

    # 步骤 3
    if not step3_generate_test_data():
        print(red("\n冒烟测试失败: 测试数据生成失败"))
        return 1

    # 步骤 4
    if not step4_import_data():
        print(red("\n冒烟测试失败: 数据导入失败"))
        return 1

    # 步骤 5
    if not step5_verify_data():
        print(red("\n冒烟测试失败: 数据验证失败"))
        return 1

    print(blue("\n" + "=" * 60))
    print(green("🎉 冒烟测试全部通过！"))
    print(blue("=" * 60))

    # 可选清理
    # step6_cleanup()

    return 0


if __name__ == "__main__":
    sys.exit(main())

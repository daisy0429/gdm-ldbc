# gdm-bench 用户手册

gdm-bench 是 GDM 图数据库的基准测试与性能测试工具, 使用 Python CLI + k6 压测引擎的组合架构, 支持 LDBC SNB 标准基准测试。

---

## 环境要求

- Python 3.9+
- GDM 图数据库服务 (standalone 或 distributed 模式)
- gdm-admin 二进制 (已包含在 `tools/` 目录)
- k6 二进制 (需通过 xk6 构建, 或使用已有 k6, 见压力测试章节)

### 安装

```bash
# 克隆项目后, 使用 uv 安装依赖 (推荐)
uv sync

# 或使用 pip
pip install -e .
```

安装后可以直接使用 `gdm-bench` 命令:

```bash
gdm-bench --help
```

也可以继续使用 `python run.py` 方式运行。

---

## 快速开始: LDBC SF0.1 数据导入

### 数据准备

如果 `data/ldbc-sf0.1/` 目录中没有完整数据, 需要先执行数据切分:

```bash
# 从 ldbc_snb_datagen_hadoop/test_data_bk 切分完整 SF0.1 数据
python scripts/prepare_ldbc_sf01.py --clean
```

数据源来自 `ldbc_snb_datagen_hadoop/test_data_bk/social_network/`, 切分后生成:
- `{name}.csv` -- 包含 header + 数据行 (gdm-admin 导入用)
- `{name}_header.csv` -- header + 第一行数据 (parser 类型推断用)

### 一键导入

使用自动化脚本完成 LDBC SF0.1 数据的导入和验证:

```bash
cd gdm-bench

# 完整导入 (含清理已有数据)
python scripts/import_ldbc_sf01_local.py --cleanup

# 仅验证配置, 不实际导入
python scripts/import_ldbc_sf01_local.py --dry-run

# 跳过导入, 仅验证已有数据
python scripts/import_ldbc_sf01_local.py --skip-import
```

### 默认连接配置

| 参数 | 环境变量 | 默认值 |
|------|----------|--------|
| GDM 地址 | `GDM_HOST` | `127.0.0.1` |
| Bolt 端口 | `GDM_PORT_BOLT` | `7690` |
| HTTP 端口 | `GDM_PORT_HTTP` | `9095` |
| gRPC 端口 | `GDM_PORT_GRPC` | `9830` |
| 用户名 | `GDM_USER` | `admin` |
| 密码 | `GDM_PASSWORD` | `admin123` |
| Space | `GDM_SPACE` | `default` |
| Graph | `GDM_GRAPH` | `ldbc_snb` |

自定义连接参数:

```bash
export GDM_HOST=127.0.0.1
export GDM_USER=admin
export GDM_PASSWORD='admin123'
export GDM_PORT_GRPC=9830

python scripts/import_ldbc_sf01_local.py --cleanup
```

### 导入流程说明

自动化脚本执行以下步骤:

1. **健康检查** -- 验证 Bolt、HTTP、gRPC 端口连通性
2. **CSV 数据统计** -- 扫描所有 LDBC CSV 文件, 统计预期数据量
3. **创建 Space** -- 通过 Bolt 协议创建 GDM Space (Graph 由 gdm-admin 自动创建)
4. **生成 manifest** -- 自动生成 `output/manifest_ldbc_sf01.toml` 导入配置
5. **Bulk 导入** -- 通过 gdm-admin 执行高性能 bulk 导入
6. **数据验证** -- 通过 Bolt 查询验证所有节点和关系的数量是否与 CSV 一致

### 导入数据量 (LDBC SF0.1 完整数据集)

| 类型 | Label | 数量 |
|------|-------|------|
| 顶点 | Comment | 2,052,169 |
| 顶点 | Post | 1,003,605 |
| 顶点 | Forum | 90,492 |
| 顶点 | Tag | 16,080 |
| 顶点 | Person | 9,892 |
| 顶点 | Organisation | 7,955 |
| 顶点 | Place | 1,460 |
| 顶点 | TagClass | 71 |
| **顶点总计** | | **3,181,724** |
| 关系 | HAS_TAG | 3,721,417 |
| 关系 | IS_LOCATED_IN | 3,073,621 |
| 关系 | HAS_CREATOR | 3,055,774 |
| 关系 | LIKES | 2,190,095 |
| 关系 | REPLY_OF | 2,052,169 |
| 关系 | HAS_MEMBER | 1,611,869 |
| 关系 | CONTAINER_OF | 1,003,605 |
| 关系 | HAS_INTEREST | 229,166 |
| 关系 | KNOWS | 180,623 |
| 关系 | HAS_MODERATOR | 90,492 |
| 关系 | WORK_AT | 21,654 |
| 关系 | HAS_TYPE | 16,080 |
| 关系 | STUDY_AT | 7,949 |
| 关系 | IS_PART_OF | 1,454 |
| 关系 | IS_SUBCLASS_OF | 70 |
| **关系总计** | | **17,256,038** |

> 以上为完整 LDBC SF0.1 数据集 (Scale Factor 0.1)。如需更大规模数据, 请使用 `python run.py data -s <SF>` 生成。

### 数据访问

导入完成后, 通过 Bolt 协议访问数据:

```python
from neo4j import GraphDatabase

driver = GraphDatabase.driver(
    "bolt://127.0.0.1:7690",
    auth=("admin", "admin123")
)

# database 参数使用 Graph 名称 (不是 Space 名称)
with driver.session(database="ldbc_snb") as session:
    # 快速统计数据量 (元数据接口, 瞬间返回)
    result = session.run("call db.meta.count()")
    meta = result.single()
    print(f"节点数: {meta['nodeCount']}, 关系数: {meta['relCount']}")
    print(f"Label数: {meta['labelCount']}, 关系类型数: {meta['relTypeCount']}")

    # 查询业务数据
    result = session.run("MATCH (n:Person) RETURN n.id AS id, n.firstName AS name LIMIT 5")
    for record in result:
        print(record)
```

> 重要: Bolt 连接的 `database` 参数应使用 Graph 名称 (如 `ldbc_snb`), 而非 Space 名称。
> 提示: 使用 `call db.meta.count()` 可快速获取节点/关系统计数, 避免 `MATCH (n) RETURN count(n)` 全图扫描的性能问题。

---

## CLI 命令参考

### 数据生成

```bash
# 生成 LDBC SF1 数据 (含切分)
python run.py data -s 1

# 仅生成原始数据
python run.py data -s 1 -og

# 仅切分已有数据
python run.py data -os
```

### 健康检查

```bash
# 检查 GDM 服务可用性
python run.py health

# 严格模式 (任一检查失败则退出码非 0)
python run.py health --strict
```

### Space/Graph 管理

```bash
# 创建 Space
python run.py space create -H 127.0.0.1 --port-grpc 9830 -u admin -p admin123 -s my_space

# 创建 Graph
python run.py graph create -H 127.0.0.1 --port-grpc 9830 -u admin -p admin123 -s my_space -g my_graph
```

### 数据导入 (CLI)

```bash
# 使用 CLI 导入 (自动生成 manifest)
python run.py importer -H 127.0.0.1 --port-grpc 9830 -u admin -p admin123 \
    -f data/ldbc-sf0.1/social_network -s default -g ldbc_snb

# 仅生成 manifest 不执行导入
python run.py importer --dry-run
```

### 压力测试

压力测试使用 k6 引擎, 需要 k6 二进制文件。可通过 xk6 构建或使用项目中已有的 k6:

```bash
# 方式 1: 构建 xk6-gdm (推荐)
cd xk6-gdm && bash build.sh

# 方式 2: 使用 gdmbase-bench-k6 中已有的 k6
export K6_BIN=/path/to/gdmbase-bench-k6/xk6-cypher/k6

# 运行所有测试场景
python run.py stress run

# 运行指定场景 (场景名使用 CamelCase 格式)
python run.py stress run -scenario LdbcStep1 --args "-u 2 -d 30s"
python run.py stress run -scenario LdbcStep2 --args "-u 50 -d 60s"

# 运行 LDBC IC 复杂查询场景
python run.py stress run -scenario LdbcIc1 --args "-u 2 -d 30s"
python run.py stress run -scenario LdbcIc7 --args "-u 10 -d 60s"

# 运行 LDBC IS 短查询场景
python run.py stress run -scenario LdbcIs1 --args "-u 50 -d 60s"

# 自定义并发数和持续时间
python run.py stress run -scenario LdbcStep1 --args "-u 10 -d 120s"

# 仅生成 k6 脚本不执行
python run.py stress run --dry-run

# 列出所有可用场景
python run.py stress scenarios
```

#### 可用测试场景

**TOML 声明式场景** (维护在 `config/scenarios.toml`):

*基础查询场景 (单参数, CSV 数据源):*

| 场景名 | Cypher 查询 | 并发梯度 | 说明 |
|--------|------------|----------|------|
| `LdbcStep1` | `MATCH (n:Person {id: $id}) RETURN n` | 50/100/200 | 单点查询 |
| `LdbcStep2` | `MATCH (n:Person {id: $id})-[:KNOWS]->(m) RETURN COUNT(m)` | 50/100/200 | 1跳邻居计数 |
| `LdbcStep3` | `MATCH (n:Person {id: $id})-[:KNOWS*1..3]->(m:Person) ...` | 50/100 | 1~3跳遍历 |
| `WriteCreateNode` | `CREATE (n:Person {id: $pk, ...}) RETURN n` | 10/50/100 | 写入场景 |

*LDBC Complex Read 场景 (多参数, param_file 数据源):*

| 场景名 | 参数列 | 并发梯度 | 说明 |
|--------|--------|----------|------|
| `LdbcIc1` | personId, firstName | 10/50/100 | 好友搜索 (shortestPath) |
| `LdbcIc2` | personId, maxDate | 10/50/100 | 最近消息 |
| `LdbcIc3` | personId, startDate, durationDays, countryXName, countryYName, endDate | 10/50/100 | 两国好友消息 |
| `LdbcIc4` | personId, startDate, durationDays, endDate | 10/50/100 | 热门标签 (新帖) |
| `LdbcIc5` | personId, minDate | 10/50/100 | 好友论坛新帖 |
| `LdbcIc6` | personId, tagName | 10/50/100 | 共同兴趣标签 |
| `LdbcIc7` | personId | 10/50/100 | 最近点赞 |
| `LdbcIc8` | personId | 10/50/100 | 最新评论回复 |
| `LdbcIc9` | personId, maxDate | 10/50/100 | 好友的朋友消息 |
| `LdbcIc10` | personId, month | 10/50/100 | 推荐好友 (生日/兴趣) |
| `LdbcIc11` | personId, countryName, workFromYear | 10/50/100 | 好友工作查询 |
| `LdbcIc12` | personId, tagClassName | 10/50/100 | 好友回复标签 |
| `LdbcIc13` | person1Id, person2Id | 10/50/100 | 最短路径 |
| `LdbcIc14` | person1Id, person2Id | 10/50/100 | 加权最短路径 |

*LDBC Short Read 场景 (单参数, param_file 数据源):*

| 场景名 | 参数列 | 并发梯度 | 说明 |
|--------|--------|----------|------|
| `LdbcIs1` | personId | 50/100/200 | Person 详情 |
| `LdbcIs2` | personId | 50/100/200 | Person 最近消息 |
| `LdbcIs3` | personId | 50/100/200 | Person 好友列表 |

**Python 类场景** (维护在 `gdm_bench/scenarios/`):

| 场景名 | 文件 | 说明 |
|--------|------|------|
| `mixed.ReadWriteMix` | `scenarios/mixed.py` | 读写混合事务 |
| `mixed.TxnConsistency` | `scenarios/mixed.py` | 事务一致性验证 |
| `stress_rampup.RampupRead` | `scenarios/stress_rampup.py` | 阶梯式递增压力 (10~1000 VUs) |

**xk6-gdm 手工脚本** (维护在 `xk6-gdm/example/`, 直接用 k6 运行):

```bash
cd xk6-gdm
./k6 run example/read/query-step1.js     # 单点查询
./k6 run example/read/khop.js            # K跳查询
./k6 run example/write/create.js         # 写入测试
./k6 run example/mixed/txn-rw.js         # 混合读写事务
```

### 报告

压测完成后, 导出报告或启动 HTTP 报告服务:

```bash
# 导出 HTML 报告 (默认)
python run.py report export -f output/<结果目录>

# 导出 CSV 报告
python run.py report export -f output/<结果目录> -t csv -o report.csv

# 启动 HTTP 报告服务 (浏览器访问 http://localhost:5050)
python run.py report serve -p 5050
```

> 提示: `report export` 不指定 `-o` 时, HTML 报告生成到当前目录的 `report.html`。

---

## 场景维护指南

gdm-bench 支持三种方式维护压测场景, 按复杂度从低到高排列:

### 方式一: TOML 声明式场景 (推荐, 最简单)

编辑 `config/scenarios.toml`, 添加新场景只需几行配置:

```toml
# 示例: 新增一个 Comment 查询场景
[ldbc.comment_lookup]
cql = "MATCH (c:Comment {id: $id}) RETURN c"
csv_path = "social_network/dynamic/comment.csv"
value_col = "id"
vus = [50, 100, 200]
rank = 15
```

**TOML 字段说明:**

*单参数场景 (使用 CSV 数据源):*

| 字段 | 必填 | 说明 |
|------|------|------|
| `cql` | 是 | Cypher 查询语句, 用 `$参数名` 表示参数化占位符 |
| `csv_path` | 是 | CSV 数据文件路径 (相对于 `DATA_FOLDER`), 第一列为参数值来源 |
| `value_col` | 否 | CSV 中用于填充参数的列名 (默认为 CQL 中的参数名) |
| `vus` | 否 | 并发梯度列表, 默认 `[50, 100, 200]` |
| `rank` | 否 | 执行顺序 (数字越小越先执行), 默认 `0` |
| `is_insert` | 否 | 是否为写入场景, 设为 `true` 时使用批量写入模板 |

*多参数场景 (使用 LDBC substitution parameter 文件):*

| 字段 | 必填 | 说明 |
|------|------|------|
| `cql` | 是 | Cypher 查询语句, 支持多个 `$参数名` 占位符 |
| `param_file` | 是 | LDBC 参数文件名 (相对于 `LDBC_PARAM_FOLDER`), 格式为 `|` 分隔带表头的文本文件 |
| `param_cols` | 是 | 参数列名列表, 对应 param_file 中的列头, 如 `["personId", "firstName"]` |
| `vus` | 否 | 并发梯度列表, 默认 `[50, 100, 200]` |
| `rank` | 否 | 执行顺序, 默认 `0` |

> 特殊列 `endDate`: 在 `param_cols` 中声明 `endDate` 时, 模板会自动计算为 `startDate + durationDays * 86400000`。

**LDBC 参数文件格式:**

`param_file` 指向的文件为 LDBC 数据生成器 (`ldbc_snb_datagen_hadoop/paramgenerator/`) 产出的 substitution parameter 文件, 格式为 `|` 分隔带表头的纯文本:

```
personId|firstName
30786325583618|Chau
17592186053645|John
4398046512818|John
```

- 第一行为列头 (与 `param_cols` 中的名称对应)
- 数据行以 `|` 分隔, 每行对应一组查询参数
- k6 运行时按轮次循环读取各行参数

本仓库中 SF0.1 的参数文件已预生成, 位于:
```
ldbc_snb_datagen_hadoop/test_data_bk/substitution_parameters/
  interactive_1_param.txt   # IC1, IS1-IS3 共用
  interactive_2_param.txt   # IC2
  ...
  interactive_14_param.txt  # IC14
```

使用时将 `LDBC_PARAM_FOLDER` 指向该目录即可:
```bash
export LDBC_PARAM_FOLDER=../ldbc_snb_datagen_hadoop/test_data_bk/substitution_parameters
```

**新增场景示例:**

```toml
# 1. 单参数场景 (CSV 数据源)
[ldbc.khop2]
cql = "MATCH (n:Person {id: $id})-[:KNOWS]->(m)-[:KNOWS]->(f) RETURN f.firstName LIMIT 10"
csv_path = "social_network/dynamic/person.csv"
value_col = "id"
vus = [20, 50, 100]
rank = 25

# 2. 多参数场景 (LDBC param_file 数据源)
[ldbc.my_complex_query]
cql = """MATCH (p:Person {id: $personId})-[:KNOWS]-(f:Person)
WHERE f.firstName = $firstName
RETURN f.id, f.lastName LIMIT 10"""
param_file = "interactive_1_param.txt"
param_cols = ["personId", "firstName"]
vus = [10, 50, 100]
rank = 30

# 3. 批量写入场景
[write.batch_create_tag]
cql = "CREATE (n:Tag {id: $pk, name: $name}) RETURN n"
is_insert = true
vus = [10, 50]
rank = 5
```

> 多参数场景使用 `k6_ldbc_query.js.j2` 模板, 从 `|` 分隔的 LDBC 参数文件中读取数据。
> 单参数场景使用 `k6_query.js.j2` 模板, 从 CSV 文件中读取数据。

添加后, 场景名自动转为 CamelCase 格式 (如 `ldbc.khop2` -> `LdbcKhop2`), 可直接使用:

```bash
# 列出所有场景, 确认新增场景已加载
python run.py stress scenarios

# 运行新场景
python run.py stress run -scenario LdbcKhop2 --args "-u 2 -d 30s"
```

### 方式二: Python 类场景

适用于需要复杂逻辑 (如多阶段压测、自定义参数生成) 的场景。

**步骤 1:** 在 `gdm_bench/scenarios/` 下创建新文件, 例如 `custom_queries.py`:

```python
from gdm_bench.common.base import BaseScenario


class BaseCustomScenario(BaseScenario):
    """自定义场景基类"""
    abstract = True
    csv_path = "social_network/dynamic/person.csv"


class PersonDetailLookup(BaseCustomScenario):
    """查询 Person 详情及其所在 Place"""
    abstract = False
    cql = "MATCH (n:Person {id: $id})-[:IS_LOCATED_IN]->(p:Place) RETURN n, p"
    rank = 70
    vus = [50, 100, 200]


class MultiHopTraversal(BaseCustomScenario):
    """多跳遍历场景 (1~5跳)"""
    abstract = False
    cql = "MATCH (n:Person {id: $id})-[:KNOWS*1..5]->(m:Person) RETURN COUNT(m)"
    rank = 71
    vus = [10, 50, 100]
```

**步骤 2:** 在 `gdm_bench/scenarios/__init__.py` 中注册新模块:

```python
from gdm_bench.scenarios import mixed
from gdm_bench.scenarios import stress_rampup
from gdm_bench.scenarios import custom_queries   # 新增
```

**步骤 3:** 运行:

```bash
python run.py stress scenarios   # 确认 CustomQueriesPersonDetailLookup 已加载
python run.py stress run -scenario custom_queries.PersonDetailLookup --args "-u 2 -d 30s"
```

### 方式三: k6 手工脚本

适用于需要精细控制 k6 行为的场景。在 `xk6-gdm/example/` 下创建 JS 脚本, 直接用 k6 运行:

```javascript
// xk6-gdm/example/custom/my_query.js
import cypher from 'k6/x/cypher'
import { check } from 'k6';

const DbConfig = {
    address: "127.0.0.1",
    httpPort: parseInt("7690"),
    user: "admin",
    password: "admin123",
    dbName: "ldbc_snb",
}

export const Driver = cypher.Driver(DbConfig)

export default function () {
    let cql = "MATCH (n:Person)-[:KNOWS]->(m) RETURN COUNT(m) LIMIT 1";
    let res = Driver.runCypher(cql);
    check(res, {'Success': res === true});
}
```

```bash
cd xk6-gdm
./k6 run example/custom/my_query.js -u 5 -d 30s
```

### 场景命名规则

| 场景来源 | 命名格式 | 运行示例 |
|---------|---------|----------|
| TOML `[ldbc.step1]` | `LdbcStep1` | `-scenario LdbcStep1` |
| TOML `[ldbc.ic1]` | `LdbcIc1` | `-scenario LdbcIc1` |
| TOML `[ldbc.is1]` | `LdbcIs1` | `-scenario LdbcIs1` |
| TOML `[write.create_node]` | `WriteCreateNode` | `-scenario WriteCreateNode` |
| Python `mixed.ReadWriteMix` | `mixed.ReadWriteMix` | `-scenario mixed.ReadWriteMix` |
| Python `custom_queries.PersonDetailLookup` | `custom_queries.PersonDetailLookup` | `-scenario custom_queries.PersonDetailLookup` |

---

## 目录结构

```
gdm-bench/
  run.py                       # CLI 入口
  gdm_bench/                   # Python 包
    setting.py                 # 全局配置 (环境变量 + 默认值)
    cli.py                     # Click CLI 定义
    controller.py              # GDM 操作控制器
    stress.py                  # 压测引擎
    scenario_loader.py         # TOML 场景加载器
    parser.py                  # LDBC CSV 解析器
  config/
    benchmark.toml             # 全局基准配置
    scenarios.toml             # 测试场景定义
    ldbc-sf0.1/                # LDBC SF0.1 配置
  data/ldbc-sf0.1/             # LDBC SF0.1 数据文件
  scripts/
    prepare_ldbc_sf01.py       # LDBC SF0.1 数据切分脚本
    import_ldbc_sf01_local.py  # LDBC SF0.1 自动化导入脚本
    health-check.sh            # 健康检查脚本
  templates/                   # Jinja2 模板
    k6_query.js.j2             # 单参数查询模板 (CSV 数据源)
    k6_ldbc_query.js.j2        # 多参数查询模板 (param_file 数据源)
    k6_insert.js.j2            # 批量写入模板
  tools/
    gdm-admin                  # GDM 管理工具 (macOS arm64)
  xk6-gdm/                     # k6 xk6 扩展 (Bolt 协议)
  output/                      # 测试输出目录
```

---

## 环境变量完整列表

| 变量 | 用途 | 默认值 |
|------|------|--------|
| `GDM_HOST` | GDM 服务地址 | `127.0.0.1` (导入脚本) / `10.86.11.245` (CLI) |
| `GDM_PORT_BOLT` | Bolt 端口 | `7690` |
| `GDM_PORT_HTTP` | HTTP 端口 | `9095` |
| `GDM_PORT_ADMIN` | Admin 端口 (旧版) | `9800` |
| `GDM_PORT_GRPC` | gRPC 端口 | `9830` |
| `GDM_USER` | 用户名 | `admin` (导入脚本) / `neo4j` (CLI) |
| `GDM_PASSWORD` | 密码 | `admin123` (导入脚本) / `password` (CLI) |
| `GDM_SPACE` | Space 名称 | `default` |
| `GDM_GRAPH` | Graph 名称 | `ldbc_snb` |
| `GDM_ADMIN_BIN` | gdm-admin 路径 | `gdm-admin` |
| `K6_BIN` | k6 二进制路径 | `scripts/k6` |
| `DATA_FOLDER` | LDBC 数据目录 | `data/ldbc-sf1` |
| `LDBC_PARAM_FOLDER` | LDBC substitution 参数文件目录 | 空 (回退到 `DATA_FOLDER`) |
| `SQLALCHEMY_URI` | 结果数据库 URI | `sqlite:///./gdm-bench.db` |
| `INFLUXDB_URL` | InfluxDB 地址 | 无 |
| `DINGDING_SECRET` | 钉钉通知密钥 | 无 |
| `DINGDING_WEBHOOK` | 钉钉 Webhook | 无 |

> 注意: 导入脚本 (`import_ldbc_sf01_local.py`) 的默认连接参数为本地开发环境 (127.0.0.1 / admin / admin123)。CLI 命令 (`run.py`) 的默认值在 `setting.py` 中定义, 可通过环境变量覆盖。

---

## 常见问题

### Q: 导入后通过 Bolt 查询不到数据?

A: 请确认 `session(database=...)` 参数使用的是 **Graph 名称** (如 `ldbc_snb`), 而非 Space 名称 (`default`)。

### Q: gdm-admin 导入报错 "graph already exists"?

A: 使用 `--cleanup` 参数在导入前清理已有 graph:
```bash
python scripts/import_ldbc_sf01_local.py --cleanup
```

### Q: 如何生成更大规模的数据?

A: 使用 data 命令指定 Scale Factor:
```bash
# 生成 SF1 数据 (约 300 万节点)
python run.py data -s 1

# 生成 SF10 数据
python run.py data -s 10
```

### Q: 压力测试前需要做什么?

A: 确保数据已导入, 并准备好 k6 二进制文件:
```bash
# 1. 设置 k6 路径
export K6_BIN=/path/to/gdmbase-bench-k6/xk6-cypher/k6

# 2. 冒烟测试 (低并发验证)
python run.py stress run -scenario LdbcStep1 --args "-u 2 -d 30s"

# 3. 运行 LDBC 标准查询 (需设置参数文件目录)
export LDBC_PARAM_FOLDER=/path/to/substitution_parameters
python run.py stress run -scenario LdbcIc1 --args "-u 2 -d 30s"

# 4. 正式压测
python run.py stress run
```

### Q: 如何用 Cypher 手动创建 Graph?

A: 正确语法为 `CREATE GRAPH <graph_name> ON <space_name>`, 不支持 `space.graph` 点号格式:
```cypher
-- 正确
CREATE GRAPH ldbc_snb ON default

-- 错误 (语法错误)
CREATE GRAPH default.ldbc_snb
```
通常不需要手动创建, `gdm-admin import --bulk` 会自动创建目标 Graph。

### Q: 新增场景后如何验证?

A: 按以下步骤验证:
```bash
# 1. 确认场景已加载
python run.py stress scenarios

# 2. 用 --dry-run 生成 k6 脚本检查
python run.py stress run -scenario <新场景名> --dry-run --no-preflight

# 3. 低并发冒烟测试
python run.py stress run -scenario <新场景名> --args "-u 2 -d 10s" --no-preflight
```

### Q: 报告导出失败, 提示 KeyError?

A: 已修复。如使用旧版本, 请更新 `gdm_bench/utils.py` 中的 `csv_dump` 函数。

### Q: k6 二进制找不到?

A: 需要通过 xk6 构建或使用已有 k6:
```bash
# 方式 1: 构建 xk6-gdm
cd xk6-gdm && bash build.sh
# k6 二进制生成在 xk6-gdm/k6

# 方式 2: 设置环境变量指向已有 k6
export K6_BIN=/path/to/k6
```

### Q: 运行 IC/IS 场景时报错找不到参数文件?

A: IC/IS 场景需要 LDBC substitution parameter 文件, 请确保:
1. 设置 `LDBC_PARAM_FOLDER` 环境变量指向参数文件所在目录
2. 目录下包含对应的 `interactive_N_param.txt` 文件 (如 `interactive_1_param.txt`)
```bash
# 设置参数文件目录
export LDBC_PARAM_FOLDER=/path/to/substitution_parameters

# 确认文件存在
ls $LDBC_PARAM_FOLDER/interactive_1_param.txt

# 运行场景
python run.py stress run -scenario LdbcIc1 --args "-u 2 -d 30s"
```
如未设置 `LDBC_PARAM_FOLDER`, 将回退到 `DATA_FOLDER` 目录查找。

### Q: IC 场景和 Step 场景有什么区别?

A: 两者使用不同的参数数据源和 k6 模板:
- **Step 场景** (LdbcStep1/2/3): 使用 `csv_path` 从 LDBC CSV 文件中提取单列参数, 适用于基础查询验证
- **IC 场景** (LdbcIc1-14): 使用 `param_file` 从 LDBC substitution parameter 文件中读取多列参数, 对应 LDBC SNB Interactive 标准查询
- **IS 场景** (LdbcIs1-3): 短查询, 同样使用 `param_file`, 但查询更简单、并发更高

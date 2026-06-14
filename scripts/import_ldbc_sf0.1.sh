#!/usr/bin/env bash
# LDBC SNB SF0.1 数据导入脚本
# 将 LDBC SF0.1 数据集通过 SSH 上传到远程 GDM 服务器并执行 bulk 导入
#
# 用法:
#   ./import_ldbc_sf0.1.sh              # 执行完整导入和验证
#   ./import_ldbc_sf0.1.sh --dry-run    # 仅验证导入计划
#   ./import_ldbc_sf0.1.sh --no-validate # 跳过导入后验证
#   ./import_ldbc_sf0.1.sh --cleanup    # 导入后清理远程临时文件
#
# 环境要求:
#   - sshpass (macOS: brew install hudochenkov/sshpass/sshpass)
#   - python3 + neo4j 驱动 (验证用)

set -euo pipefail

# ---- 目录定义 ----
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
LOCAL_LDBC_DATA_DIR="${PROJECT_ROOT}/../ldbc_snb_datagen_hadoop/test_data/social_network"
LOCAL_MANIFEST="${PROJECT_ROOT}/config/ldbc-sf0.1/ldbc_snb_interactive_csvbasic.manifest.toml"

# ---- 服务端连接信息 ----
REMOTE_HOST="10.86.11.245"
REMOTE_ADMIN_PORT="9830"
REMOTE_BOLT_PORT="7690"
REMOTE_SSH_USER="root"
REMOTE_SSH_PASSWORD="stmt@2026"

# ---- GDM 服务端 binary ----
REMOTE_GDM_ADMIN="/ssd/workspace/gdm-v0.1.0.preview-linux-amd64-2.17-v0.1.0.preview-20260528.578/standalone/bin/gdm-admin"

# ---- GDM 连接参数 ----
GDM_USER="admin"
GDM_PASSWORD="admin123"
SPACE="default"
GRAPH="ldbc_snb"

# ---- 远程临时目录 ----
REMOTE_TEMP_DIR="/tmp/gdm-ldbc-sf0.1-$(date +%Y%m%d_%H%M%S)"

# ---- 选项 ----
DRY_RUN=false
NO_VALIDATE=false
CLEANUP=false

# ---- 颜色输出 ----
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info()  { echo -e "${GREEN}[INFO]${NC}  $(date '+%H:%M:%S') $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC}  $(date '+%H:%M:%S') $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $(date '+%H:%M:%S') $*"; }
log_step()  { echo -e "${BLUE}[STEP]${NC}  $(date '+%H:%M:%S') $*"; }
log_sep()   { echo "================================================================"; }

# ---- SSH/SCP 包装函数 ----
ssh_exec() {
    sshpass -p "${REMOTE_SSH_PASSWORD}" \
        ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
            -o ConnectTimeout=10 -o LogLevel=ERROR \
            "${REMOTE_SSH_USER}@${REMOTE_HOST}" "$@"
}

scp_upload() {
    sshpass -p "${REMOTE_SSH_PASSWORD}" \
        scp -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
            -o ConnectTimeout=10 -o LogLevel=ERROR -o Compression=yes \
            "$1" "${REMOTE_SSH_USER}@${REMOTE_HOST}:$2"
}

# ---- 参数解析 ----
parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --dry-run)     DRY_RUN=true; shift ;;
            --no-validate) NO_VALIDATE=true; shift ;;
            --cleanup)     CLEANUP=true; shift ;;
            -h|--help)
                cat <<EOF
LDBC SNB SF0.1 数据导入脚本

用法:
  $0 [OPTIONS]

选项:
  --dry-run      仅验证导入计划，不实际导入数据
  --no-validate  跳过导入后的数据验证
  --cleanup      导入完成后清理远程临时文件
  -h, --help     显示帮助信息

示例:
  # 完整导入
  $0

  # 仅验证配置
  $0 --dry-run

  # 导入并清理临时文件
  $0 --cleanup

导入命令等价于:
  bin/gdm-admin --user admin --password admin123 import \\
    --manifest ldbc_snb_interactive_csvbasic.manifest.toml \\
    --import-root /path/to/social_network \\
    --graph ldbc_snb --errors-out ./import-errs.jsonl --bulk
EOF
                exit 0
                ;;
            *)
                log_error "未知参数: $1"
                exit 1
                ;;
        esac
    done
}

# ---- 前置条件检查 ----
check_prerequisites() {
    log_step "检查前置条件"

    if ! command -v sshpass >/dev/null 2>&1; then
        log_error "未安装 sshpass，请执行: brew install hudochenkov/sshpass/sshpass"
        exit 1
    fi

    if [[ ! -f "${LOCAL_MANIFEST}" ]]; then
        log_error "manifest 文件不存在: ${LOCAL_MANIFEST}"
        exit 1
    fi

    if [[ ! -d "${LOCAL_LDBC_DATA_DIR}" ]]; then
        log_error "LDBC 数据目录不存在: ${LOCAL_LDBC_DATA_DIR}"
        exit 1
    fi

    # 检查 SSH 连接
    log_info "检查 SSH 连接..."
    if ! ssh_exec "echo ok" >/dev/null 2>&1; then
        log_error "SSH 连接失败: ${REMOTE_SSH_USER}@${REMOTE_HOST}"
        exit 1
    fi
    log_info "SSH 连接正常"

    # 检查远程 gdm-admin
    log_info "检查远程 gdm-admin..."
    if ! ssh_exec "test -f ${REMOTE_GDM_ADMIN}" >/dev/null 2>&1; then
        log_error "远程 gdm-admin 不存在: ${REMOTE_GDM_ADMIN}"
        exit 1
    fi
    log_info "远程 gdm-admin 存在"

    # 检查 space
    log_info "检查图空间 ${SPACE}..."
    local admin_base="${REMOTE_GDM_ADMIN} -u ${GDM_USER} -p ${GDM_PASSWORD} -H ${REMOTE_HOST} -P ${REMOTE_ADMIN_PORT}"
    if ! ssh_exec "${admin_base} catalog space list 2>/dev/null" | grep -q "${SPACE}"; then
        log_error "图空间 ${SPACE} 不存在，请先创建"
        exit 1
    fi
    log_info "图空间 ${SPACE} 已存在"

    # 如果 graph 已存在，删除之（bulk 模式要求空图）
    if [[ "${DRY_RUN}" != true ]]; then
        log_info "检查是否需要清理残留 graph ${GRAPH}..."
        if ssh_exec "${admin_base} catalog graph list 2>/dev/null" | grep -q "${GRAPH}"; then
            log_warn "graph ${GRAPH} 已存在，删除以支持 bulk 全量导入..."
            ssh_exec "${admin_base} catalog graph delete -g ${GRAPH} 2>&1" || true
            sleep 2
        fi
    fi
}

# ---- 上传数据到服务器 ----
upload_data() {
    log_step "上传 LDBC 数据到远程服务器"
    log_info "本地数据目录: ${LOCAL_LDBC_DATA_DIR}"
    log_info "远程临时目录: ${REMOTE_TEMP_DIR}"

    ssh_exec "mkdir -p ${REMOTE_TEMP_DIR}/dynamic ${REMOTE_TEMP_DIR}/static"

    # 上传 manifest
    log_info "上传 manifest..."
    scp_upload "${LOCAL_MANIFEST}" "${REMOTE_TEMP_DIR}/ldbc_snb_interactive_csvbasic.manifest.toml"

    # 上传静态数据
    log_info "上传静态数据 (static/)..."
    for csv_file in "${LOCAL_LDBC_DATA_DIR}/static/"*.csv; do
        local filename=$(basename "${csv_file}")
        scp_upload "${csv_file}" "${REMOTE_TEMP_DIR}/static/${filename}"
    done

    # 上传动态数据
    log_info "上传动态数据 (dynamic/)..."
    for csv_file in "${LOCAL_LDBC_DATA_DIR}/dynamic/"*.csv; do
        local filename=$(basename "${csv_file}")
        [[ "${filename}" == updateStream* ]] && continue
        scp_upload "${csv_file}" "${REMOTE_TEMP_DIR}/dynamic/${filename}"
    done

    log_info "数据上传完成"
}

# ---- 执行导入 ----
run_import() {
    log_step "执行数据导入"

    local manifest_name="ldbc_snb_interactive_csvbasic.manifest.toml"

    # 构建导入命令 (参考开发者提供的命令格式)
    # bin/gdm-admin --user admin --password admin123 import
    #   --manifest ldbc_snb_interactive_csvbasic.manifest.toml
    #   --import-root <data_dir> --graph ldbc_snb
    #   --errors-out ./import-errs.jsonl --bulk
    local import_cmd="${REMOTE_GDM_ADMIN}"
    import_cmd="${import_cmd} --user ${GDM_USER} --password ${GDM_PASSWORD}"
    import_cmd="${import_cmd} -H ${REMOTE_HOST} -P ${REMOTE_ADMIN_PORT}"
    import_cmd="${import_cmd} import"
    import_cmd="${import_cmd} --manifest ${REMOTE_TEMP_DIR}/${manifest_name}"
    import_cmd="${import_cmd} --import-root ${REMOTE_TEMP_DIR}"
    import_cmd="${import_cmd} --graph ${GRAPH}"
    import_cmd="${import_cmd} --errors-out ${REMOTE_TEMP_DIR}/import-errs.jsonl"

    if [[ "${DRY_RUN}" == true ]]; then
        import_cmd="${import_cmd} --dry-run"
        log_info "模式: dry-run (仅验证)"
    else
        import_cmd="${import_cmd} --bulk"
        import_cmd="${import_cmd} --bulk-allow-spill"
        log_info "模式: bulk 全量导入 (bulk-allow-spill)"
    fi

    log_info "导入命令: ${import_cmd}"

    ssh_exec "${import_cmd}" 2>&1 || true
}

# ---- 验证导入结果 ----
verify_import() {
    if [[ "${DRY_RUN}" == true ]] || [[ "${NO_VALIDATE}" == true ]]; then
        return 0
    fi

    log_sep
    log_step "验证导入结果"
    log_sep

    # 检查图是否创建
    local admin_base="${REMOTE_GDM_ADMIN} -u ${GDM_USER} -p ${GDM_PASSWORD} -H ${REMOTE_HOST} -P ${REMOTE_ADMIN_PORT}"
    if ssh_exec "${admin_base} catalog graph list 2>/dev/null" | grep -q "${GRAPH}"; then
        log_info "图 ${GRAPH} 已创建"
    else
        log_warn "未找到图 ${GRAPH}"
    fi

    # 通过 Bolt 执行验证查询
    log_info "通过 Bolt 协议验证数据..."
    python3 -c "
from neo4j import GraphDatabase

queries = [
    ('Person', 'MATCH (n:Person) RETURN count(n) AS cnt'),
    ('Comment', 'MATCH (n:Comment) RETURN count(n) AS cnt'),
    ('Post', 'MATCH (n:Post) RETURN count(n) AS cnt'),
    ('Forum', 'MATCH (n:Forum) RETURN count(n) AS cnt'),
    ('Place', 'MATCH (n:Place) RETURN count(n) AS cnt'),
    ('Organisation', 'MATCH (n:Organisation) RETURN count(n) AS cnt'),
    ('Tag', 'MATCH (n:Tag) RETURN count(n) AS cnt'),
    ('TagClass', 'MATCH (n:TagClass) RETURN count(n) AS cnt'),
    ('KNOWS', 'MATCH (:Person)-[r:KNOWS]->(:Person) RETURN count(r) AS cnt'),
    ('HAS_CREATOR', 'MATCH ()-[r:HAS_CREATOR]->() RETURN count(r) AS cnt'),
    ('REPLY_OF', 'MATCH ()-[r:REPLY_OF]->() RETURN count(r) AS cnt'),
    ('CONTAINER_OF', 'MATCH ()-[r:CONTAINER_OF]->() RETURN count(r) AS cnt'),
    ('HAS_MEMBER', 'MATCH ()-[r:HAS_MEMBER]->() RETURN count(r) AS cnt'),
    ('HAS_MODERATOR', 'MATCH ()-[r:HAS_MODERATOR]->() RETURN count(r) AS cnt'),
    ('HAS_TAG', 'MATCH ()-[r:HAS_TAG]->() RETURN count(r) AS cnt'),
    ('HAS_INTEREST', 'MATCH ()-[r:HAS_INTEREST]->() RETURN count(r) AS cnt'),
    ('HAS_TYPE', 'MATCH ()-[r:HAS_TYPE]->() RETURN count(r) AS cnt'),
    ('IS_LOCATED_IN', 'MATCH ()-[r:IS_LOCATED_IN]->() RETURN count(r) AS cnt'),
    ('IS_PART_OF', 'MATCH ()-[r:IS_PART_OF]->() RETURN count(r) AS cnt'),
    ('IS_SUBCLASS_OF', 'MATCH ()-[r:IS_SUBCLASS_OF]->() RETURN count(r) AS cnt'),
    ('LIKES', 'MATCH ()-[r:LIKES]->() RETURN count(r) AS cnt'),
    ('STUDY_AT', 'MATCH ()-[r:STUDY_AT]->() RETURN count(r) AS cnt'),
    ('WORK_AT', 'MATCH ()-[r:WORK_AT]->() RETURN count(r) AS cnt'),
    ('样本Person', 'MATCH (n:Person) RETURN n.id AS id, n.firstName AS fn, n.lastName AS ln LIMIT 3'),
]

ok, fail = 0, 0
try:
    driver = GraphDatabase.driver('bolt://${REMOTE_HOST}:${REMOTE_BOLT_PORT}', auth=('${GDM_USER}', '${GDM_PASSWORD}'))
    with driver.session(database='${SPACE}') as session:
        for name, cypher in queries:
            try:
                r = session.run(cypher)
                records = [dict(rec) for rec in r]
                if name == '样本Person':
                    print(f'  {name}:')
                    for rec in records:
                        print(f'    id={rec.get(\"id\")}, {rec.get(\"fn\")} {rec.get(\"ln\")}')
                else:
                    cnt = records[0].get('cnt', 0) if records else 0
                    status = 'OK' if (cnt > 0) else 'EMPTY'
                    print(f'  {name}: {cnt} ({status})')
                ok += 1
            except Exception as e:
                print(f'  {name}: FAILED - {e}')
                fail += 1
    driver.close()
except Exception as e:
    print(f'  连接失败: {e}')
    fail = len(queries)

print(f'\n  验证: {ok} 项通过, {fail} 项失败')
" 2>&1
}

# ---- 打印导入统计 ----
print_statistics() {
    if [[ "${DRY_RUN}" == true ]]; then
        return 0
    fi

    log_sep
    log_step "导入统计汇总"
    log_sep

    python3 -c "
from neo4j import GraphDatabase

try:
    driver = GraphDatabase.driver('bolt://${REMOTE_HOST}:${REMOTE_BOLT_PORT}', auth=('${GDM_USER}', '${GDM_PASSWORD}'))
    with driver.session(database='${SPACE}') as session:
        node_labels = ['Person', 'Comment', 'Post', 'Forum', 'Place', 'Organisation', 'Tag', 'TagClass']
        total_nodes = 0
        for label in node_labels:
            r = session.run(f'MATCH (n:{label}) RETURN count(n) AS cnt')
            cnt = r.single()['cnt']
            total_nodes += cnt
            print(f'  {label}: {cnt}')

        print(f'  ---')
        print(f'  总节点: {total_nodes}')

        edge_labels = ['KNOWS', 'HAS_CREATOR', 'REPLY_OF', 'CONTAINER_OF', 'HAS_MEMBER', 'HAS_MODERATOR', 'HAS_INTEREST', 'HAS_TYPE', 'IS_LOCATED_IN', 'IS_PART_OF', 'IS_SUBCLASS_OF', 'LIKES', 'STUDY_AT', 'WORK_AT', 'HAS_TAG']
        total_edges = 0
        for label in edge_labels:
            r = session.run(f'MATCH ()-[r:{label}]->() RETURN count(r) AS cnt')
            cnt = r.single()['cnt']
            total_edges += cnt
            print(f'  {label}: {cnt}')

        print(f'  ---')
        print(f'  总关系: {total_edges}')

    driver.close()
except Exception as e:
    print(f'  统计查询失败: {e}')
" 2>&1
}

# ---- 清理远程临时文件 ----
cleanup_remote() {
    if [[ "${DRY_RUN}" == true ]]; then
        log_info "dry-run 模式，保留远程临时文件: ${REMOTE_TEMP_DIR}"
        return 0
    fi

    if [[ "${CLEANUP}" == true ]]; then
        log_info "清理远程临时文件: ${REMOTE_TEMP_DIR}"
        ssh_exec "rm -rf ${REMOTE_TEMP_DIR}" || true
    else
        log_info "远程临时文件保留: ${REMOTE_SSH_USER}@${REMOTE_HOST}:${REMOTE_TEMP_DIR}"
        log_info "使用 --cleanup 参数可在下次运行时清理"
    fi
}

# ---- 主流程 ----
main() {
    parse_args "$@"

    log_sep
    log_info "LDBC SNB SF0.1 数据导入"
    log_info "目标: ${REMOTE_HOST}:${REMOTE_ADMIN_PORT}"
    log_info "Space: ${SPACE}, Graph: ${GRAPH}"
    [[ "${DRY_RUN}" == true ]] && log_info "模式: dry-run (仅验证)"
    log_sep

    check_prerequisites
    upload_data
    run_import

    if [[ "${DRY_RUN}" != true ]]; then
        verify_import
        print_statistics
    fi

    cleanup_remote

    log_sep
    log_info "导入流程完成"
    log_sep
}

main "$@"

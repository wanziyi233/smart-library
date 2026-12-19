#!/usr/bin/env bash
# 数据库逻辑备份脚本（全量）：mysqldump / mariadb-dump 均可
# 用法： bash scripts/backup.sh [备份目录]
# 说明： 脚本读取项目根目录 .env；未设置 DB_BACKUP_USER 时使用 DB_ADMIN_USER。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="${DB_PORT:-3306}"
DB_NAME="${DB_NAME:-smart_library}"
DB_BACKUP_USER="${DB_BACKUP_USER:-${DB_ADMIN_USER:-root}}"
DB_BACKUP_PASSWORD="${DB_BACKUP_PASSWORD:-${DB_ADMIN_PASSWORD:-}}"
BACKUP_DIR="${1:-${BACKUP_DIR:-backups}}"
STAMP="$(date +%Y%m%d_%H%M%S)"
OUT_FILE="${BACKUP_DIR}/${DB_NAME}_full_${STAMP}.sql.gz"

DUMP_BIN="${DUMP_BIN:-}"
if [ -z "$DUMP_BIN" ]; then
  if command -v mysqldump >/dev/null 2>&1; then DUMP_BIN="mysqldump";
  elif command -v mariadb-dump >/dev/null 2>&1; then DUMP_BIN="mariadb-dump";
  else echo "[ERROR] 未找到 mysqldump 或 mariadb-dump，请安装 MySQL/MariaDB 客户端" >&2; exit 1; fi
fi

mkdir -p "$BACKUP_DIR"
export MYSQL_PWD="$DB_BACKUP_PASSWORD"
"$DUMP_BIN" \
  --host="$DB_HOST" --port="$DB_PORT" --user="$DB_BACKUP_USER" \
  --single-transaction --quick --routines --triggers --events \
  --default-character-set=utf8mb4 --hex-blob \
  --databases "$DB_NAME" | gzip -9 > "$OUT_FILE"
unset MYSQL_PWD

# 生成 SHA-256 校验值，恢复前先核对完整性
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum "$OUT_FILE" > "${OUT_FILE}.sha256"
elif command -v shasum >/dev/null 2>&1; then
  shasum -a 256 "$OUT_FILE" > "${OUT_FILE}.sha256"
fi

echo "[OK] 备份完成：$OUT_FILE"
echo "[OK] 文件大小：$(du -h "$OUT_FILE" | cut -f1)"

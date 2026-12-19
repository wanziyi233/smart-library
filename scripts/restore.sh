#!/usr/bin/env bash
# 从备份文件恢复数据库
# 用法： bash scripts/restore.sh backups/smart_library_full_20261219_120000.sql.gz
# 注意： 恢复会覆盖同名库中的现有对象，请先在测试环境验证备份文件。
set -euo pipefail
if [ $# -lt 1 ]; then
  echo "用法： bash scripts/restore.sh <备份文件.sql.gz 或 .sql>" >&2
  exit 1
fi
BACKUP_FILE="$1"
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
DB_BACKUP_USER="${DB_BACKUP_USER:-${DB_ADMIN_USER:-root}}"
DB_BACKUP_PASSWORD="${DB_BACKUP_PASSWORD:-${DB_ADMIN_PASSWORD:-}}"
MYSQL_BIN="${MYSQL_BIN:-}"
if [ -z "$MYSQL_BIN" ]; then
  if command -v mysql >/dev/null 2>&1; then MYSQL_BIN="mysql";
  elif command -v mariadb >/dev/null 2>&1; then MYSQL_BIN="mariadb";
  else echo "[ERROR] 未找到 mysql 或 mariadb 客户端" >&2; exit 1; fi
fi

if [ -f "${BACKUP_FILE}.sha256" ] && command -v sha256sum >/dev/null 2>&1; then
  sha256sum -c "${BACKUP_FILE}.sha256"
fi

export MYSQL_PWD="$DB_BACKUP_PASSWORD"
if [[ "$BACKUP_FILE" == *.gz ]]; then
  gunzip -c "$BACKUP_FILE" | "$MYSQL_BIN" --host="$DB_HOST" --port="$DB_PORT" --user="$DB_BACKUP_USER" --default-character-set=utf8mb4
else
  "$MYSQL_BIN" --host="$DB_HOST" --port="$DB_PORT" --user="$DB_BACKUP_USER" --default-character-set=utf8mb4 < "$BACKUP_FILE"
fi
unset MYSQL_PWD
echo "[OK] 恢复完成：$BACKUP_FILE"
echo "[NEXT] 建议执行一致性校验： SELECT SUM(total_copies), SUM(available_count) FROM book;"

#!/usr/bin/env python3
"""初始化智慧图书馆数据库：按顺序执行 sql/ 下的全部脚本。

用法：
    python scripts/init_db.py                 # 删除并重建 smart_library（谨慎）
    python scripts/init_db.py --no-drop       # 不删除已有库（表已存在时会报错）
    python scripts/init_db.py --skip-roles    # 跳过 06_roles.sql

环境变量（可写入 .env）：
    DB_HOST=127.0.0.1  DB_PORT=3306  DB_ADMIN_USER=root  DB_ADMIN_PASSWORD=你的密码
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parents[1]


def load_env() -> None:
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def split_sql(text: str):
    """按 DELIMITER 指令拆分 SQL，支持存储过程/触发器中的 $$ 块。"""
    delimiter = ";"
    buffer = ""
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        upper = stripped.upper()
        if upper.startswith("DELIMITER "):
            delimiter = stripped.split(None, 1)[1].strip()
            continue
        buffer += line
        if buffer.rstrip().endswith(delimiter):
            statement = buffer.rstrip()[: -len(delimiter)].strip()
            buffer = ""
            if statement:
                yield statement
    if buffer.strip():
        yield buffer.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="初始化 smart_library 数据库")
    parser.add_argument("--no-drop", action="store_true", help="不删除已存在的数据库")
    parser.add_argument("--skip-roles", action="store_true", help="跳过账号与角色脚本")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    load_env()
    host = os.getenv("DB_HOST", "127.0.0.1")
    port = int(os.getenv("DB_PORT", "3306"))
    user = os.getenv("DB_ADMIN_USER", os.getenv("DB_USER", "root"))
    password = os.getenv("DB_ADMIN_PASSWORD", os.getenv("DB_PASSWORD", ""))

    conn = pymysql.connect(host=host, port=port, user=user, password=password,
                           charset="utf8mb4", autocommit=True)
    try:
        with conn.cursor() as cur:
            if not args.no_drop:
                cur.execute("DROP DATABASE IF EXISTS smart_library")
                if not args.quiet:
                    print("[1/6] 已清理旧数据库")
            files = [
                "01_schema.sql",
                "02_triggers.sql",
                "03_procedures.sql",
                "04_views.sql",
                "05_seed.sql",
            ]
            if not args.skip_roles:
                files.append("06_roles.sql")
            for idx, filename in enumerate(files, start=1):
                path = ROOT / "sql" / filename
                sql_text = path.read_text(encoding="utf-8")
                count = 0
                for statement in split_sql(sql_text):
                    cur.execute(statement)
                    count += 1
                if not args.quiet:
                    print(f"[{idx}/{len(files)}] {filename} 执行成功（{count} 条语句）")
    finally:
        conn.close()

    if not args.quiet:
        print("数据库初始化完成。默认应用账号：lib_app / LibApp@2026（请及时修改）。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"[ERROR] 初始化失败：{exc}", file=sys.stderr)
        sys.exit(1)

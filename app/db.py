"""数据访问基础设施：连接管理、参数化查询、事务上下文与存储过程调用。"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterable

import pymysql
from flask import current_app, g
from pymysql.cursors import DictCursor


def get_db() -> pymysql.connections.Connection:
    """每个请求复用一个连接，请求结束由 close_db 关闭。"""
    if "db" not in g:
        cfg = current_app.config
        g.db = pymysql.connect(
            host=cfg["DB_HOST"],
            port=int(cfg["DB_PORT"]),
            user=cfg["DB_USER"],
            password=cfg["DB_PASSWORD"],
            database=cfg["DB_NAME"],
            charset="utf8mb4",
            cursorclass=DictCursor,
            autocommit=True,
            connect_timeout=5,
            read_timeout=15,
            write_timeout=15,
        )
    return g.db


def close_db(_exc: BaseException | None = None) -> None:
    conn = g.pop("db", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


def query_all(sql: str, args: Iterable[Any] = ()) -> list[dict]:
    with get_db().cursor() as cur:
        params = tuple(args)
        cur.execute(sql, params if params else None)
        return list(cur.fetchall())


def query_one(sql: str, args: Iterable[Any] = ()) -> dict | None:
    with get_db().cursor() as cur:
        params = tuple(args)
        cur.execute(sql, params if params else None)
        return cur.fetchone()


def scalar(sql: str, args: Iterable[Any] = ()) -> Any:
    row = query_one(sql, args)
    if not row:
        return None
    return next(iter(row.values()))


def execute(sql: str, args: Iterable[Any] = ()) -> int:
    """执行 INSERT/UPDATE/DELETE，返回 lastrowid。"""
    with get_db().cursor() as cur:
        params = tuple(args)
        cur.execute(sql, params if params else None)
        return cur.lastrowid


def execute_rowcount(sql: str, args: Iterable[Any] = ()) -> int:
    with get_db().cursor() as cur:
        params = tuple(args)
        cur.execute(sql, params if params else None)
        return cur.rowcount


@contextmanager
def transaction():
    """多语句事务：异常自动回滚；存储过程内部自行管理事务，不在此上下文中调用。"""
    conn = get_db()
    conn.begin()
    try:
        with conn.cursor() as cur:
            yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def call_proc(name: str, in_args: Iterable[Any] = (), out_count: int = 0) -> tuple | None:
    """调用存储过程并读取 OUT 参数。

    PyMySQL 的 callproc 会把第 i 个参数写入会话变量 @_<proc>_<i>，
    存储过程执行后通过 SELECT 读取 OUT 位置对应的会话变量。
    """
    in_args = list(in_args)
    placeholders = in_args + [0] * out_count
    with get_db().cursor() as cur:
        cur.callproc(name, placeholders)
        if not out_count:
            return None
        offset = len(in_args)
        exprs = [f"@_{name}_{i} AS out_{j}" for j, i in enumerate(range(offset, offset + out_count))]
        cur.execute("SELECT " + ", ".join(exprs))
        row = cur.fetchone()
        return tuple(row[f"out_{j}"] for j in range(out_count))


def friendly_db_error(exc: Exception) -> str:
    """将数据库业务异常转换为可展示的中文提示，不泄露底层 SQL。"""
    code = exc.args[0] if exc.args else None
    if code == 1644 and len(exc.args) > 1:
        return str(exc.args[1])
    if code == 1062:
        return "操作失败：数据已存在或违反唯一性约束"
    if code == 1452:
        return "操作失败：关联的数据不存在"
    if code == 1451:
        return "操作失败：该数据已被其他业务记录引用，不能删除"
    if code == 3819 or code == 4025:
        return "操作失败：数据不满足完整性约束"
    current_app.logger.exception("数据库异常: %s", exc)
    return "系统繁忙，请稍后重试；若持续失败请联系管理员"

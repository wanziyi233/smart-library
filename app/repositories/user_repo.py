"""账号数据访问。"""
from __future__ import annotations

from app.db import execute, query_one


def find_by_username(username: str) -> dict | None:
    return query_one(
        """SELECT user_id, username, password_hash, role, reader_id, display_name, enabled
             FROM app_user WHERE username = %s""",
        (username,),
    )


def touch_login(user_id: int) -> None:
    execute("UPDATE app_user SET last_login_at = NOW() WHERE user_id = %s", (user_id,))


def username_exists(username: str) -> bool:
    return query_one("SELECT 1 AS x FROM app_user WHERE username = %s", (username,)) is not None

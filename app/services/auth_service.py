"""登录认证服务。"""
from __future__ import annotations

from app.repositories import user_repo
from app.security import verify_password
from app.services.common import run_db
from app.services.errors import BusinessError


def authenticate(username: str, password: str) -> dict:
    username = (username or "").strip()
    password = password or ""
    if not username or not password:
        raise BusinessError("请输入用户名和密码")
    user = run_db(user_repo.find_by_username, username)
    if not user or not verify_password(user["password_hash"], password):
        raise BusinessError("用户名或密码错误，请重新输入")
    if not user["enabled"]:
        raise BusinessError("该账号已被停用，请联系系统管理员")
    run_db(user_repo.touch_login, user["user_id"])
    user.pop("password_hash", None)
    return user

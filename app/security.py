"""认证、授权、CSRF 与密码安全工具。"""
from __future__ import annotations

import secrets
from functools import wraps
from urllib.parse import urlparse

from flask import abort, current_app, flash, g, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from app.db import query_one


def hash_password(password: str) -> str:
    return generate_password_hash(password, method="pbkdf2:sha256", salt_length=16)


def verify_password(password_hash: str, password: str) -> bool:
    return check_password_hash(password_hash, password)


def csrf_token() -> str:
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def validate_csrf() -> None:
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return
    expected = session.get("_csrf_token")
    supplied = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
    if not expected or not supplied or not secrets.compare_digest(expected, supplied):
        abort(400, description="表单校验失败（CSRF Token 无效），请刷新页面后重试")


def load_logged_in_user() -> None:
    user_id = session.get("user_id")
    g.user = None
    if user_id is None:
        return
    user = query_one(
        """SELECT u.user_id, u.username, u.role, u.reader_id, u.display_name, u.enabled,
                  r.reader_no, r.department
             FROM app_user u
             LEFT JOIN reader r ON r.reader_id = u.reader_id
            WHERE u.user_id = %s""",
        (user_id,),
    )
    if user and user["enabled"]:
        g.user = user
        g.reader_id = user["reader_id"]
    else:
        session.clear()


def is_staff() -> bool:
    return bool(g.get("user") and g.user["role"] in ("ADMIN", "LIBRARIAN"))


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            if request.accept_mimetypes.best == "application/json":
                return {"ok": False, "message": "请先登录"}, 401
            flash("请先登录后再继续操作", "warning")
            return redirect(url_for("auth.login", next=request.full_path))
        return view(*args, **kwargs)

    return wrapped


def roles_required(*roles: str):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if g.user["role"] not in roles:
                abort(403, description="您的账号角色无权访问该功能")
            return view(*args, **kwargs)

        return wrapped

    return decorator


def safe_next_url(target: str | None, fallback: str) -> str:
    """仅允许站内相对地址，防止开放重定向。"""
    if not target:
        return fallback
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc or not target.startswith("/"):
        return fallback
    return target

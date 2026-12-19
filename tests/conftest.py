"""pytest 公共夹具：每个用例前重建演示数据库，保证测试相互隔离、结果可复现。"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pymysql
import pytest
from pymysql.cursors import DictCursor

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import load_env  # noqa: E402

load_env()

from app import create_app  # noqa: E402


def db_settings() -> dict:
    return {
        "host": os.getenv("DB_HOST", "127.0.0.1"),
        "port": int(os.getenv("DB_PORT", "3306")),
        "user": os.getenv("DB_USER", "lib_app"),
        "password": os.getenv("DB_PASSWORD", "LibApp@2026"),
        "database": os.getenv("DB_NAME", "smart_library"),
    }


def reset_database() -> None:
    env = os.environ.copy()
    env.setdefault("DB_ADMIN_USER", "root")
    env.setdefault("DB_ADMIN_PASSWORD", "")
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "init_db.py"), "--quiet"],
        cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"数据库初始化失败：{proc.stdout}\n{proc.stderr}")


@pytest.fixture(autouse=True)
def _fresh_database():
    reset_database()
    yield


@pytest.fixture()
def app():
    application = create_app({"TESTING": True, "SECRET_KEY": "pytest-secret"})
    return application


@pytest.fixture()
def db():
    conn = pymysql.connect(charset="utf8mb4", cursorclass=DictCursor, autocommit=True, **db_settings())
    try:
        yield conn
    finally:
        conn.close()


# ------------------------- 测试辅助函数 -------------------------
TOKEN_RE = re.compile(r'name="csrf_token" value="([^"]+)"')


def token_from(html: str) -> str:
    match = TOKEN_RE.search(html)
    assert match, "页面中未找到 CSRF Token"
    return match.group(1)


def login(client, username: str, password: str):
    page = client.get("/login")
    resp = client.post("/login", data={
        "username": username, "password": password, "csrf_token": token_from(page.get_data(as_text=True)),
    }, follow_redirects=False)
    assert resp.status_code == 302, f"登录失败：{resp.status_code}"
    return resp


def fresh_token(client, path: str = "/catalog") -> str:
    resp = client.get(path, follow_redirects=True)
    assert resp.status_code == 200
    return token_from(resp.get_data(as_text=True))


def post_form(client, url: str, data: dict | None = None, token_page: str = "/catalog",
              follow_redirects: bool = True):
    payload = dict(data or {})
    payload["csrf_token"] = fresh_token(client, token_page)
    return client.post(url, data=payload, follow_redirects=follow_redirects)


def fetchone(sql: str, args=()):
    conn = pymysql.connect(charset="utf8mb4", cursorclass=DictCursor, autocommit=True, **db_settings())
    try:
        with conn.cursor() as cur:
            params = tuple(args) if args else None
            cur.execute(sql, params)
            return cur.fetchone()
    finally:
        conn.close()


def fetchall(sql: str, args=()):
    conn = pymysql.connect(charset="utf8mb4", cursorclass=DictCursor, autocommit=True, **db_settings())
    try:
        with conn.cursor() as cur:
            params = tuple(args) if args else None
            cur.execute(sql, params)
            return cur.fetchall()
    finally:
        conn.close()


def execute(sql: str, args=()) -> None:
    conn = pymysql.connect(charset="utf8mb4", cursorclass=DictCursor, autocommit=True, **db_settings())
    try:
        with conn.cursor() as cur:
            params = tuple(args) if args else None
            cur.execute(sql, params)
    finally:
        conn.close()


@pytest.fixture()
def admin_client(app):
    client = app.test_client()
    login(client, "admin", "Admin@123")
    return client


@pytest.fixture()
def staff_client(app):
    client = app.test_client()
    login(client, "lib01", "Lib@12345")
    return client


@pytest.fixture()
def reader_client(app):
    client = app.test_client()
    login(client, "2026001", "Reader@123")
    return client


@pytest.fixture()
def reader5_client(app):
    client = app.test_client()
    login(client, "2026005", "Reader@123")
    return client

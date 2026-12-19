"""应用配置：敏感信息优先从环境变量 / .env 读取。"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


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


load_env()


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me-in-production")
    DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
    DB_PORT = int(os.getenv("DB_PORT", "3306"))
    DB_USER = os.getenv("DB_USER", "lib_app")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "LibApp@2026")
    DB_NAME = os.getenv("DB_NAME", "smart_library")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_NAME = "smartlib_session"
    PERMANENT_SESSION_LIFETIME = 7200
    APP_NAME = "智慧图书馆借阅管理系统"
    ITEMS_PER_PAGE = 12

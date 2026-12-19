"""服务层通用异常包装：将数据库错误转换为 BusinessError。"""
from __future__ import annotations

from app.db import friendly_db_error
from app.services.errors import BusinessError


def run_db(func, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except BusinessError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise BusinessError(friendly_db_error(exc)) from exc

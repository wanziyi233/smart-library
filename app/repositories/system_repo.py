"""系统配置参数数据访问。"""
from __future__ import annotations

from app.db import execute, query_all, query_one, transaction


def list_configs() -> list[dict]:
    return query_all(
        """SELECT config_key, config_value, value_type, description, updated_at
             FROM system_config ORDER BY FIELD(config_key,
                'loan_period_months', 'fine_per_day', 'max_renewals', 'renew_period_months',
                'reservation_hold_days', 'default_borrow_limit', 'max_borrow_limit',
                'lost_compensation_rate')"""
    )


def get_config(key: str) -> dict | None:
    return query_one("SELECT * FROM system_config WHERE config_key = %s", (key,))


def get_int(key: str, default: int) -> int:
    row = get_config(key)
    try:
        return int(row["config_value"]) if row else default
    except (TypeError, ValueError):
        return default


def update_config(key: str, value: str) -> int:
    return execute(
        "UPDATE system_config SET config_value = %s WHERE config_key = %s", (value, key)
    )


def update_configs(values: dict[str, str], actor_id: int | None, detail: str = "") -> None:
    with transaction() as cur:
        for key, value in values.items():
            cur.execute(
                "UPDATE system_config SET config_value = %s WHERE config_key = %s",
                (value, key),
            )
        cur.execute(
            """INSERT INTO audit_log (actor_id, action, target_type, target_id, detail)
               VALUES (%s, 'UPDATE_CONFIG', 'system_config', 'global', %s)""",
            (actor_id, detail[:500]),
        )

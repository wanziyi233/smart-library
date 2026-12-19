"""审计日志查询。"""
from __future__ import annotations

from app.db import query_all


def list_audit_logs(limit: int = 120) -> list[dict]:
    return query_all(
        """SELECT a.log_id, a.actor_id, u.display_name AS actor_name, u.role AS actor_role,
                  a.action, a.target_type, a.target_id, a.detail, a.created_at
             FROM audit_log a
             LEFT JOIN app_user u ON u.user_id = a.actor_id
            ORDER BY a.log_id DESC LIMIT %s""",
        (limit,),
    )

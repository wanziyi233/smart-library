"""应用工厂：创建 Flask 应用、注册蓝图、请求钩子与模板过滤器。"""
from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal

from flask import Flask, g, render_template, request
from werkzeug.exceptions import HTTPException

from config import Config
from app.db import close_db, query_one
from app.security import csrf_token, load_logged_in_user, validate_csrf
from app.services import circulation_service
from app.services.errors import BusinessError

STATUS_LABELS = {
    "AVAILABLE": "在架可借", "BORROWED": "借出中", "RESERVED": "预约保留",
    "LOST": "已遗失", "DAMAGED": "破损", "WITHDRAWN": "已注销",
    "RETURNED": "已归还", "ACTIVE": "正常", "FROZEN": "冻结", "CANCELLED": "已注销/取消",
    "WAITING": "排队中", "READY": "待到馆借阅", "FULFILLED": "已借阅", "EXPIRED": "已过期",
    "UNPAID": "未缴纳", "PAID": "已缴纳", "WAIVED": "已免除",
    "OVERDUE": "逾期罚款", "DAMAGE": "破损赔偿",
}
ROLE_LABELS = {"ADMIN": "系统管理员", "LIBRARIAN": "馆员", "READER": "读者"}


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    # ---------- 请求钩子 ----------
    app.before_request(validate_csrf)
    app.before_request(load_logged_in_user)
    app.before_request(_expire_stale_reservations)
    app.teardown_appcontext(close_db)

    # ---------- 蓝图 ----------
    from app.web.auth import auth_bp
    from app.web.main import main_bp
    from app.web.circulation import circulation_bp
    from app.web.readers import readers_bp
    from app.web.admin import admin_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(circulation_bp)
    app.register_blueprint(readers_bp)
    app.register_blueprint(admin_bp)

    # ---------- 模板过滤器与上下文 ----------
    @app.template_filter("money")
    def money(value) -> str:
        if value is None:
            return "0.00"
        return f"{Decimal(str(value)):.2f}"

    @app.template_filter("datefmt")
    def datefmt(value) -> str:
        if not value:
            return "—"
        if isinstance(value, (date, datetime)):
            return value.strftime("%Y-%m-%d")
        return str(value)[:10]

    @app.template_filter("dtfmt")
    def dtfmt(value) -> str:
        if not value:
            return "—"
        if isinstance(value, datetime):
            return value.strftime("%Y-%m-%d %H:%M")
        return str(value)[:16]

    @app.template_filter("status_label")
    def status_label(value) -> str:
        return STATUS_LABELS.get(value, value or "—")

    @app.template_filter("role_label")
    def role_label(value) -> str:
        return ROLE_LABELS.get(value, value or "—")

    @app.context_processor
    def inject_globals():
        user = g.get("user")
        unread = 0
        if user and user.get("reader_id"):
            try:
                row = query_one(
                    "SELECT COUNT(*) AS n FROM notification WHERE reader_id = %s AND is_read = 0",
                    (user["reader_id"],),
                )
                unread = row["n"] if row else 0
            except Exception:  # noqa: BLE001
                unread = 0
        return {
            "current_user": user,
            "is_staff_user": bool(user and user["role"] in ("ADMIN", "LIBRARIAN")),
            "is_admin_user": bool(user and user["role"] == "ADMIN"),
            "csrf_token": csrf_token,
            "unread_count": unread,
            "today": date.today(),
            "app_name": app.config["APP_NAME"],
        }

    @app.errorhandler(400)
    def handle_400(err):
        return render_template("errors/error.html", code=400, title="请求无效",
                               message=getattr(err, "description", "请求参数不正确，请返回重试。")), 400

    @app.errorhandler(403)
    def handle_403(err):
        return render_template("errors/error.html", code=403, title="无访问权限",
                               message=getattr(err, "description", "当前账号无权访问该页面。")), 403

    @app.errorhandler(404)
    def handle_404(_err):
        return render_template("errors/error.html", code=404, title="页面不存在",
                               message="您访问的页面不存在或已被移除。"), 404

    @app.errorhandler(500)
    def handle_500(err):
        app.logger.error("服务器内部错误: %s", err)
        return render_template("errors/error.html", code=500, title="系统暂时不可用",
                               message="系统处理请求时出现异常，请稍后重试；若持续出现请联系管理员。"), 500

    return app


def _expire_stale_reservations() -> None:
    """请求进入时懒清理过期预约；数据库不可用时不影响页面渲染，由后续业务页面提示。"""
    if request.endpoint == "static" or g.get("user") is None:
        return
    try:
        circulation_service.expire_stale(g.user["user_id"])
    except Exception:  # noqa: BLE001
        pass

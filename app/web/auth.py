"""登录与退出蓝图。"""
from __future__ import annotations

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for

from app.security import safe_next_url
from app.services import auth_service
from app.services.errors import BusinessError

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if g.get("user"):
        return redirect(url_for("main.home"))
    error = None
    username = ""
    next_url = request.values.get("next", "")
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        try:
            user = auth_service.authenticate(username, request.form.get("password") or "")
        except BusinessError as exc:
            error = exc.message
        else:
            session.clear()
            session["user_id"] = user["user_id"]
            session.permanent = True
            flash(f"欢迎回来，{user['display_name']}（{ {'ADMIN': '系统管理员', 'LIBRARIAN': '馆员', 'READER': '读者'}[user['role']] }）", "success")
            fallback = url_for("main.my_home") if user["role"] == "READER" else url_for("main.dashboard")
            return redirect(safe_next_url(next_url, fallback))
    return render_template("auth/login.html", error=error, username=username, next_url=next_url)


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("您已安全退出系统", "success")
    return redirect(url_for("auth.login"))

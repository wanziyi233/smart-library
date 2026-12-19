"""首页、工作台、馆藏目录与读者个人中心蓝图。"""
from __future__ import annotations

from flask import (Blueprint, abort, flash, g, redirect, render_template, request,
                   url_for)

from app.repositories import reader_repo
from app.security import login_required, roles_required
from app.services import catalog_service, circulation_service, reader_service, stats_service
from app.services.errors import BusinessError

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def home():
    if not g.get("user"):
        return redirect(url_for("auth.login"))
    if g.user["role"] == "READER":
        return redirect(url_for("main.my_home"))
    return redirect(url_for("main.dashboard"))


@main_bp.route("/dashboard")
@roles_required("ADMIN", "LIBRARIAN")
def dashboard():
    data = stats_service.dashboard_data()
    return render_template("dashboard.html", **data)


@main_bp.route("/catalog")
@login_required
def catalog():
    page = request.args.get("page", "1")
    keyword = request.args.get("q", "")
    category_id = request.args.get("category", "")
    available_only = request.args.get("available", "") == "1"
    data = catalog_service.list_catalog_page(keyword, category_id, available_only, page,
                                             per_page=12)
    return render_template("catalog/list.html", **data)


@main_bp.route("/catalog/<int:book_id>")
@login_required
def catalog_detail(book_id: int):
    detail = catalog_service.get_book_detail(book_id)
    if not detail:
        abort(404)
    my_reservation = None
    has_active_loan = False
    readers = []
    if g.user["role"] == "READER":
        my_reservation = next(
            (r for r in detail["reservations"]
             if r["reader_id"] == g.reader_id and r["status"] in ("READY", "WAITING")), None
        )
        active = reader_repo.list_active_loans(g.reader_id)
        has_active_loan = any(loan["book_id"] == book_id for loan in active)
    else:
        readers = reader_service.list_readers()[0:200]
    ready_copy = None
    if my_reservation and my_reservation["status"] == "READY":
        ready_copy = next((c for c in detail["copies"] if c["copy_id"] == my_reservation["copy_id"]), None)
    return render_template("catalog/detail.html", my_reservation=my_reservation,
                           ready_copy=ready_copy, has_active_loan=has_active_loan,
                           readers=readers, **detail)


@main_bp.route("/my")
@roles_required("READER")
def my_home():
    data = reader_service.reader_self_data(g.reader_id)
    if not data:
        abort(404)
    return render_template("reader/home.html", **data)


@main_bp.route("/my/notifications/read", methods=["POST"])
@roles_required("READER")
def read_notifications():
    reader_service.mark_notifications_read(g.reader_id)
    flash("通知已全部标记为已读", "success")
    return redirect(url_for("main.my_home") + "#notifications")


@main_bp.route("/my/renew/<int:loan_id>", methods=["POST"])
@roles_required("READER")
def my_renew(loan_id: int):
    try:
        result = circulation_service.renew_loan(loan_id, g.user["user_id"], g.reader_id)
        flash(result["message"], "success")
    except BusinessError as exc:
        flash(exc.message, "error")
    return redirect(url_for("main.my_home") + "#loans")


@main_bp.route("/my/cancel-reservation/<int:reservation_id>", methods=["POST"])
@roles_required("READER")
def my_cancel_reservation(reservation_id: int):
    try:
        result = circulation_service.cancel_reservation(reservation_id, g.reader_id, g.user["user_id"])
        flash(result["message"], "success")
    except BusinessError as exc:
        flash(exc.message, "error")
    return redirect(url_for("main.my_home") + "#reservations")


@main_bp.route("/my/pay/<int:fine_id>", methods=["POST"])
@roles_required("READER")
def my_pay_fine(fine_id: int):
    try:
        result = circulation_service.pay_fine(fine_id, g.user["user_id"], owner_reader_id=g.reader_id)
        flash(result["message"], "success")
    except BusinessError as exc:
        flash(exc.message, "error")
    return redirect(url_for("main.my_home") + "#fines")

"""流通业务蓝图：借阅台、借还书、续借、预约、罚款与遗失处理。"""
from __future__ import annotations

from flask import (Blueprint, flash, g, redirect, render_template, request, url_for)

from app.repositories import fine_repo, loan_repo, reservation_repo, stats_repo
from app.security import roles_required, safe_next_url
from app.services import catalog_service, circulation_service, reader_service
from app.services.errors import BusinessError

circulation_bp = Blueprint("circulation", __name__, url_prefix="/circulation")


def _back(default_endpoint: str = "circulation.desk"):
    target = safe_next_url(request.form.get("next"), url_for(default_endpoint))
    return redirect(target)


@circulation_bp.route("/")
@roles_required("ADMIN", "LIBRARIAN")
def desk():
    keyword = (request.args.get("q") or "").strip()
    overdue_only = request.args.get("overdue") == "1"
    active = loan_repo.list_active(keyword, overdue_only)
    readers = reader_service.list_readers()
    overdue_count = sum(1 for r in active if r["overdue_days"] > 0)
    return render_template(
        "circulation/desk.html",
        active_loans=active, readers=readers,
        barcodes=catalog_service.available_barcodes(),
        keyword=keyword, overdue_only=overdue_only, overdue_count=overdue_count,
        fines_preview=fine_repo.list_fines("UNPAID")[:6],
    )


@circulation_bp.route("/borrow", methods=["POST"])
@roles_required("ADMIN", "LIBRARIAN")
def borrow():
    try:
        result = circulation_service.borrow_book(
            request.form.get("reader_id", ""), request.form.get("barcode", ""),
            g.user["user_id"],
        )
        flash(result["message"], "success")
    except BusinessError as exc:
        flash(exc.message, "error")
    return _back()


@circulation_bp.route("/return", methods=["POST"])
@roles_required("ADMIN", "LIBRARIAN")
def return_book():
    try:
        result = circulation_service.return_book(request.form.get("barcode", ""), g.user["user_id"])
        flash(result["message"], "success" if result["overdue_days"] == 0 else "warning")
    except BusinessError as exc:
        flash(exc.message, "error")
    return _back()


@circulation_bp.route("/renew/<int:loan_id>", methods=["POST"])
@roles_required("ADMIN", "LIBRARIAN")
def renew(loan_id: int):
    try:
        result = circulation_service.renew_loan(loan_id, g.user["user_id"])
        flash(result["message"], "success")
    except BusinessError as exc:
        flash(exc.message, "error")
    return _back()


@circulation_bp.route("/report-loss/<int:loan_id>", methods=["POST"])
@roles_required("ADMIN", "LIBRARIAN")
def report_loss(loan_id: int):
    try:
        result = circulation_service.report_loss(
            loan_id, request.form.get("remark", ""), g.user["user_id"]
        )
        flash(result["message"], "warning")
    except BusinessError as exc:
        flash(exc.message, "error")
    return _back()


@circulation_bp.route("/pay/<int:fine_id>", methods=["POST"])
@roles_required("ADMIN", "LIBRARIAN")
def pay_fine(fine_id: int):
    try:
        result = circulation_service.pay_fine(fine_id, g.user["user_id"])
        flash(result["message"], "success")
    except BusinessError as exc:
        flash(exc.message, "error")
    return _back()


@circulation_bp.route("/reserve", methods=["POST"])
@roles_required("ADMIN", "LIBRARIAN", "READER")
def reserve():
    if g.user["role"] == "READER":
        reader_id = g.reader_id
    else:
        reader_id = request.form.get("reader_id", "")
    book_id = request.form.get("book_id", "")
    try:
        result = circulation_service.reserve_book(reader_id, book_id, g.user["user_id"])
        flash(result["message"], "success")
    except BusinessError as exc:
        flash(exc.message, "error")
        if g.user["role"] == "READER":
            return redirect(url_for("main.catalog_detail", book_id=book_id) if str(book_id).isdigit()
                            else url_for("main.catalog"))
    return _back("main.catalog")


@circulation_bp.route("/cancel-reservation/<int:reservation_id>", methods=["POST"])
@roles_required("ADMIN", "LIBRARIAN")
def cancel_reservation(reservation_id: int):
    try:
        result = circulation_service.cancel_reservation(reservation_id, None, g.user["user_id"])
        flash(result["message"], "success")
    except BusinessError as exc:
        flash(exc.message, "error")
    return _back("circulation.reservations")


@circulation_bp.route("/fines")
@roles_required("ADMIN", "LIBRARIAN")
def fines():
    status = request.args.get("status", "")
    keyword = (request.args.get("q") or "").strip()
    if status not in ("UNPAID", "PAID"):
        status = ""
    rows = fine_repo.list_fines(status, keyword)
    return render_template("circulation/fines.html", fines=rows, status=status,
                           keyword=keyword, stats=fine_repo.fine_stats())


@circulation_bp.route("/reservations")
@roles_required("ADMIN", "LIBRARIAN")
def reservations():
    status = request.args.get("status", "")
    if status not in ("WAITING", "READY", "FULFILLED", "CANCELLED", "EXPIRED"):
        status = ""
    rows = reservation_repo.list_queue(None, status)
    counts = {row["status"]: row["n"] for row in stats_repo.reservation_status_counts()}
    return render_template("circulation/reservations.html", reservations=rows,
                           status=status, counts=counts)


# 供模板中的读者选择器复用
@circulation_bp.app_context_processor
def _inject_reader_helpers():
    return {"reader_status_label": lambda s: {"ACTIVE": "正常", "LOST": "已挂失",
                                              "FROZEN": "已冻结", "CANCELLED": "已注销"}.get(s, s)}

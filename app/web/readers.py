"""读者管理蓝图：建档、编辑、详情、借阅证挂失与恢复。"""
from __future__ import annotations

from flask import (Blueprint, abort, flash, g, redirect, render_template, request,
                   url_for)

from app.repositories import reader_repo, system_repo
from app.security import roles_required, safe_next_url
from app.services import circulation_service, reader_service
from app.services.common import run_db
from app.services.errors import BusinessError

readers_bp = Blueprint("readers", __name__, url_prefix="/readers")


@readers_bp.route("/")
@roles_required("ADMIN", "LIBRARIAN")
def index():
    keyword = (request.args.get("q") or "").strip()
    card_status = request.args.get("status", "")
    rows = reader_service.list_readers(keyword, card_status)
    return render_template("readers/list.html", readers=rows, keyword=keyword,
                           card_status=card_status)


@readers_bp.route("/new", methods=["GET", "POST"])
@roles_required("ADMIN", "LIBRARIAN")
def new():
    default_limit = system_repo.get_int("default_borrow_limit", 5)
    max_limit = system_repo.get_int("max_borrow_limit", 20)
    form_data = request.form if request.method == "POST" else {}
    if request.method == "POST":
        try:
            result = reader_service.create_reader(request.form, g.user["user_id"])
        except BusinessError as exc:
            flash(exc.message, "error")
        else:
            flash(result["message"], "success")
            return redirect(url_for("readers.detail", reader_id=result["reader_id"]))
    return render_template("readers/form.html", mode="new", reader=None, form_data=form_data,
                           default_limit=default_limit, max_limit=max_limit)


@readers_bp.route("/<int:reader_id>")
@roles_required("ADMIN", "LIBRARIAN")
def detail(reader_id: int):
    data = reader_service.get_reader_page(reader_id)
    if not data:
        abort(404)
    return render_template("readers/detail.html", **data)


@readers_bp.route("/<int:reader_id>/edit", methods=["GET", "POST"])
@roles_required("ADMIN", "LIBRARIAN")
def edit(reader_id: int):
    existing = run_db(reader_repo.get_reader, reader_id)
    if not existing:
        abort(404)
    if request.method == "POST":
        try:
            result = reader_service.update_reader(reader_id, request.form, g.user["user_id"])
        except BusinessError as exc:
            flash(exc.message, "error")
        else:
            flash(result["message"], "success")
            return redirect(url_for("readers.detail", reader_id=reader_id))
        form_data = request.form
    else:
        form_data = existing
    return render_template("readers/form.html", mode="edit", reader=existing, form_data=form_data,
                           default_limit=existing["max_borrow"],
                           max_limit=system_repo.get_int("max_borrow_limit", 20))


@readers_bp.route("/<int:reader_id>/limit", methods=["POST"])
@roles_required("ADMIN", "LIBRARIAN")
def change_limit(reader_id: int):
    try:
        result = reader_service.change_borrow_limit(
            reader_id, int(request.form.get("card_id") or 0), request.form.get("max_borrow"),
            g.user["user_id"],
        )
        flash(result["message"], "success")
    except (BusinessError, ValueError) as exc:
        flash(getattr(exc, "message", "可借上限参数不正确"), "error")
    return redirect(url_for("readers.detail", reader_id=reader_id) + "#card")


@readers_bp.route("/card/<int:card_id>/report-lost", methods=["POST"])
@roles_required("ADMIN", "LIBRARIAN")
def report_lost(card_id: int):
    try:
        result = circulation_service.report_card_lost(card_id, g.user["user_id"])
        flash(result["message"], "warning")
    except BusinessError as exc:
        flash(exc.message, "error")
    target = safe_next_url(request.form.get("next"), url_for("readers.index"))
    return redirect(target)


@readers_bp.route("/card/<int:card_id>/restore", methods=["POST"])
@roles_required("ADMIN", "LIBRARIAN")
def restore(card_id: int):
    try:
        result = circulation_service.restore_card(card_id, request.form.get("remark", ""),
                                                 g.user["user_id"])
        flash(result["message"], "success")
    except BusinessError as exc:
        flash(exc.message, "error")
    target = safe_next_url(request.form.get("next"), url_for("readers.index"))
    return redirect(target)

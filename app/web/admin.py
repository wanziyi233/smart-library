"""报表、采编维护、系统参数与审计日志蓝图。"""
from __future__ import annotations

from datetime import date

from flask import (Blueprint, abort, flash, g, redirect, render_template, request,
                   url_for)

from app.repositories import admin_repo, book_repo
from app.security import roles_required
from app.services import admin_service, catalog_service, stats_service
from app.services.errors import BusinessError

admin_bp = Blueprint("admin", __name__)


@admin_bp.route("/reports")
@roles_required("ADMIN", "LIBRARIAN")
def reports():
    return render_template("admin/reports.html", **stats_service.report_data())


@admin_bp.route("/admin/books/new", methods=["GET", "POST"])
@roles_required("ADMIN")
def book_new():
    options = catalog_service.admin_book_options()
    if request.method == "POST":
        try:
            book_id = catalog_service.create_book(request.form)
        except BusinessError as exc:
            flash(exc.message, "error")
        else:
            flash("图书书目已创建，请继续登记馆藏副本，使图书可以借阅。", "success")
            return redirect(url_for("admin.book_edit", book_id=book_id) + "#copies")
        form_data = request.form
    else:
        form_data = {"language": "中文"}
    return render_template("admin/book_form.html", mode="new", book=None,
                           form_data=form_data, options=options)


@admin_bp.route("/admin/books/<int:book_id>/edit", methods=["GET", "POST"])
@roles_required("ADMIN")
def book_edit(book_id: int):
    book = book_repo.get_book(book_id)
    if not book:
        abort(404)
    options = catalog_service.admin_book_options()
    if request.method == "POST":
        try:
            catalog_service.update_book(book_id, request.form)
        except BusinessError as exc:
            flash(exc.message, "error")
        else:
            flash("书目信息已更新。", "success")
            return redirect(url_for("admin.book_edit", book_id=book_id))
        form_data = request.form
    else:
        form_data = book
    copies = catalog_service.get_book_detail(book_id)["copies"]
    return render_template("admin/book_form.html", mode="edit", book=book,
                           form_data=form_data, options=options, copies=copies,
                           default_acquired=date.today().isoformat())


@admin_bp.route("/admin/books/<int:book_id>/copies/new", methods=["POST"])
@roles_required("ADMIN")
def copy_new(book_id: int):
    try:
        result = catalog_service.add_copy(book_id, request.form)
        flash(f"馆藏副本已登记（副本 #{result}），书目总数与在架数量已由触发器自动更新。", "success")
    except BusinessError as exc:
        flash(exc.message, "error")
    return redirect(url_for("admin.book_edit", book_id=book_id) + "#copies")


@admin_bp.route("/admin/copies/<int:copy_id>/edit", methods=["GET", "POST"])
@roles_required("ADMIN")
def copy_edit(copy_id: int):
    copy = book_repo.get_copy(copy_id)
    if not copy:
        abort(404)
    if request.method == "POST":
        try:
            catalog_service.update_copy(copy_id, request.form)
        except BusinessError as exc:
            flash(exc.message, "error")
        else:
            flash(f"副本 {copy['barcode']} 已更新，在架数量已同步。", "success")
            return redirect(url_for("admin.book_edit", book_id=copy["book_id"]) + "#copies")
        form_data = request.form
    else:
        form_data = copy
    return render_template("admin/copy_form.html", copy=copy, form_data=form_data)


@admin_bp.route("/admin/settings", methods=["GET", "POST"])
@roles_required("ADMIN")
def settings():
    if request.method == "POST":
        try:
            result = admin_service.update_settings(request.form, g.user["user_id"])
        except BusinessError as exc:
            flash(exc.message, "error")
            values = {row["config_key"]: request.form.get(row["config_key"], "")
                      for row in admin_service.list_settings()}
        else:
            flash(result["message"], "success")
            return redirect(url_for("admin.settings"))
    else:
        values = None
    rows = admin_service.list_settings()
    if values:
        for row in rows:
            row["config_value"] = values.get(row["config_key"], row["config_value"])
    return render_template("admin/settings.html", settings=rows)


@admin_bp.route("/admin/audit")
@roles_required("ADMIN")
def audit():
    return render_template("admin/audit.html", logs=admin_repo.list_audit_logs(150))

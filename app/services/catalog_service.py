"""采编与馆藏管理服务：图书书目、副本维护及馆藏查询。"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

from app.repositories import book_repo, reservation_repo
from app.services.common import run_db
from app.services.errors import BusinessError

BARCODE_RE = re.compile(r"^[A-Z0-9-]{4,32}$")
ISBN_RE = re.compile(r"^\d{10}$|^\d{13}$")
ALLOWED_EDIT_STATUS = ("AVAILABLE", "DAMAGED", "WITHDRAWN")


def list_catalog_page(keyword: str = "", category_id: str | int | None = None,
                      available_only: bool = False, page: int | str = 1,
                      per_page: int = 12) -> dict:
    keyword = (keyword or "").strip()[:80]
    try:
        category = int(category_id) if category_id else None
    except (TypeError, ValueError):
        category = None
    try:
        page_num = max(int(page), 1)
    except (TypeError, ValueError):
        page_num = 1
    books, total = run_db(
        book_repo.list_catalog, keyword, category, bool(available_only), page_num, per_page
    )
    pages = max((total + per_page - 1) // per_page, 1)
    if page_num > pages:
        page_num = pages
        books, total = run_db(
            book_repo.list_catalog, keyword, category, bool(available_only), page_num, per_page
        )
    return {
        "books": books, "total": total, "page": page_num, "pages": pages,
        "keyword": keyword, "category_id": category, "available_only": bool(available_only),
        "categories": run_db(book_repo.list_categories),
    }


def get_book_detail(book_id: int) -> dict | None:
    book = run_db(book_repo.get_book, book_id)
    if not book:
        return None
    copies = run_db(book_repo.list_copies, book_id)
    copies_grouped = {status: [c for c in copies if c["status"] == status]
                      for status in ("AVAILABLE", "RESERVED", "BORROWED", "DAMAGED", "LOST", "WITHDRAWN")}
    reservations = run_db(reservation_repo.active_for_book, book_id)
    return {"book": book, "copies": copies, "copies_grouped": copies_grouped,
            "reservations": reservations}


def _clean_book_form(form) -> dict:
    isbn = re.sub(r"[\s-]", "", (form.get("isbn") or "").strip())
    if not ISBN_RE.match(isbn):
        raise BusinessError("ISBN 必须为 10 位或 13 位数字（可带连字符）")
    title = (form.get("title") or "").strip()
    author = (form.get("author") or "").strip()
    if not (1 <= len(title) <= 200):
        raise BusinessError("书名不能为空且不超过 200 个字符")
    if not (1 <= len(author) <= 120):
        raise BusinessError("作者不能为空且不超过 120 个字符")
    translator = (form.get("translator") or "").strip()
    if len(translator) > 120:
        raise BusinessError("译者姓名不超过 120 个字符")
    try:
        category_id = int(form.get("category_id") or 0)
        publisher_id = int(form.get("publisher_id") or 0)
    except (TypeError, ValueError):
        raise BusinessError("请选择图书分类和出版社") from None
    category_ids = {c["category_id"] for c in run_db(book_repo.list_categories)}
    publisher_ids = {p["publisher_id"] for p in run_db(book_repo.list_publishers)}
    if category_id not in category_ids:
        raise BusinessError("所选图书分类不存在")
    if publisher_id not in publisher_ids:
        raise BusinessError("所选出版社不存在")
    try:
        price = Decimal((form.get("price") or "").strip())
    except (InvalidOperation, ValueError):
        raise BusinessError("定价必须为合法金额") from None
    if price < 0 or price > 9999.99:
        raise BusinessError("定价应在 0.00 至 9999.99 元之间")
    price = price.quantize(Decimal("0.01"))
    publish_date = (form.get("publish_date") or "").strip() or None
    if publish_date:
        try:
            date.fromisoformat(publish_date)
        except ValueError:
            raise BusinessError("出版日期格式应为 YYYY-MM-DD") from None
    language = (form.get("language") or "中文").strip()[:20] or "中文"
    summary = (form.get("summary") or "").strip()
    if len(summary) > 1000:
        raise BusinessError("内容简介不超过 1000 个字符")
    return {
        "isbn": isbn, "title": title, "author": author, "translator": translator or None,
        "category_id": category_id, "publisher_id": publisher_id,
        "publish_date": publish_date, "price": price, "language": language,
        "summary": summary or None,
    }


def create_book(form) -> int:
    data = _clean_book_form(form)
    if run_db(book_repo.find_book_by_isbn, data["isbn"]):
        raise BusinessError("该 ISBN 已存在，请勿重复录入")
    return run_db(book_repo.create_book, data)


def update_book(book_id: int, form) -> None:
    if not run_db(book_repo.get_book, book_id):
        raise BusinessError("图书不存在")
    data = _clean_book_form(form)
    if run_db(book_repo.find_book_by_isbn, data["isbn"], book_id):
        raise BusinessError("该 ISBN 已被其他图书使用")
    run_db(book_repo.update_book, book_id, data)


def add_copy(book_id: int, form) -> int:
    if not run_db(book_repo.get_book, book_id):
        raise BusinessError("图书不存在")
    barcode = (form.get("barcode") or "").strip().upper()
    if not BARCODE_RE.match(barcode):
        raise BusinessError("馆藏条码应为 4—32 位大写字母、数字或连字符")
    location = (form.get("location") or "").strip()
    if not (1 <= len(location) <= 80):
        raise BusinessError("存放位置不能为空且不超过 80 个字符")
    acquired_at = (form.get("acquired_at") or "").strip() or date.today().isoformat()
    try:
        date.fromisoformat(acquired_at)
    except ValueError:
        raise BusinessError("入藏日期格式应为 YYYY-MM-DD") from None
    remark = (form.get("remark") or "").strip()
    if len(remark) > 200:
        raise BusinessError("备注不超过 200 个字符")
    if run_db(book_repo.get_copy_by_barcode, barcode):
        raise BusinessError(f"馆藏条码 {barcode} 已存在")
    return run_db(book_repo.create_copy, book_id, barcode, location, acquired_at, "AVAILABLE", remark)


def update_copy(copy_id: int, form) -> None:
    copy = run_db(book_repo.get_copy, copy_id)
    if not copy:
        raise BusinessError("馆藏副本不存在")
    location = (form.get("location") or "").strip()
    if not (1 <= len(location) <= 80):
        raise BusinessError("存放位置不能为空且不超过 80 个字符")
    requested = (form.get("status") or copy["status"]).strip()
    if requested not in ALLOWED_EDIT_STATUS:
        raise BusinessError("人工维护仅支持在架、破损、注销三种状态；借出、预约保留与遗失由业务事务维护")
    if copy["status"] not in ALLOWED_EDIT_STATUS:
        if requested != copy["status"]:
            raise BusinessError(f"副本当前为 {copy['status']} 状态，不能手工改为 {requested}，请先办理归还或相关业务")
        target_status = copy["status"]
    else:
        target_status = requested
    remark = (form.get("remark") or "").strip()
    if len(remark) > 200:
        raise BusinessError("备注不超过 200 个字符")
    run_db(book_repo.update_copy, copy_id, location, target_status, remark)


def admin_book_options() -> dict:
    return {
        "categories": run_db(book_repo.list_categories),
        "publishers": run_db(book_repo.list_publishers),
    }


def available_barcodes() -> list[dict]:
    return run_db(book_repo.list_available_barcodes)

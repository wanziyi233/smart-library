"""图书书目、分类、出版社与馆藏副本数据访问。"""
from __future__ import annotations

from typing import Any

from app.db import execute, query_all, query_one


def list_categories() -> list[dict]:
    return query_all(
        """SELECT c.category_id, c.name, c.description,
                  (SELECT COUNT(*) FROM book b WHERE b.category_id = c.category_id) AS book_count
             FROM category c ORDER BY c.category_id"""
    )


def list_publishers() -> list[dict]:
    return query_all("SELECT publisher_id, name FROM publisher ORDER BY name")


def list_catalog(keyword: str = "", category_id: int | None = None,
                 available_only: bool = False, page: int = 1, per_page: int = 12) -> tuple[list[dict], int]:
    where = ["1 = 1"]
    args: list[Any] = []
    if keyword:
        like = f"%{keyword}%"
        where.append("(title LIKE %s OR author LIKE %s OR isbn LIKE %s)")
        args.extend([like, like, like])
    if category_id:
        where.append("category_id = %s")
        args.append(category_id)
    if available_only:
        where.append("available_count > 0")
    clause = " AND ".join(where)
    total = query_one(f"SELECT COUNT(*) AS n FROM v_book_catalog WHERE {clause}", args)["n"]
    offset = max(page - 1, 0) * per_page
    rows = query_all(
        f"""SELECT * FROM v_book_catalog
             WHERE {clause}
             ORDER BY (available_count > 0) DESC, book_id ASC
             LIMIT %s OFFSET %s""",
        args + [per_page, offset],
    )
    return rows, total


def get_book(book_id: int) -> dict | None:
    return query_one("SELECT * FROM v_book_catalog WHERE book_id = %s", (book_id,))


def find_book_by_isbn(isbn: str, exclude_id: int | None = None) -> dict | None:
    sql = "SELECT book_id, title FROM book WHERE isbn = %s"
    args: list[Any] = [isbn]
    if exclude_id:
        sql += " AND book_id <> %s"
        args.append(exclude_id)
    return query_one(sql, args)


def list_copies(book_id: int) -> list[dict]:
    return query_all(
        """SELECT * FROM v_copy_detail WHERE book_id = %s
            ORDER BY FIELD(status, 'AVAILABLE', 'RESERVED', 'BORROWED', 'DAMAGED', 'LOST', 'WITHDRAWN'),
                     barcode""",
        (book_id,),
    )


def get_copy(copy_id: int) -> dict | None:
    return query_one("SELECT * FROM v_copy_detail WHERE copy_id = %s", (copy_id,))


def get_copy_by_barcode(barcode: str) -> dict | None:
    return query_one("SELECT * FROM v_copy_detail WHERE barcode = %s", (barcode,))


def list_available_barcodes() -> list[dict]:
    return query_all(
        """SELECT barcode, title, location FROM v_copy_detail
            WHERE status = 'AVAILABLE' ORDER BY barcode LIMIT 300"""
    )


def create_book(data: dict) -> int:
    return execute(
        """INSERT INTO book (isbn, title, author, translator, category_id, publisher_id,
                             publish_date, price, language, summary)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (
            data["isbn"], data["title"], data["author"], data.get("translator") or None,
            data["category_id"], data["publisher_id"], data.get("publish_date") or None,
            data["price"], data.get("language") or "中文", data.get("summary") or None,
        ),
    )


def update_book(book_id: int, data: dict) -> None:
    execute(
        """UPDATE book
              SET isbn = %s, title = %s, author = %s, translator = %s,
                  category_id = %s, publisher_id = %s, publish_date = %s,
                  price = %s, language = %s, summary = %s
            WHERE book_id = %s""",
        (
            data["isbn"], data["title"], data["author"], data.get("translator") or None,
            data["category_id"], data["publisher_id"], data.get("publish_date") or None,
            data["price"], data.get("language") or "中文", data.get("summary") or None,
            book_id,
        ),
    )


def create_copy(book_id: int, barcode: str, location: str, acquired_at: str,
                status: str = "AVAILABLE", remark: str | None = None) -> int:
    return execute(
        """INSERT INTO copy (barcode, book_id, location, status, acquired_at, remark)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        (barcode, book_id, location, status, acquired_at, remark or None),
    )


def update_copy(copy_id: int, location: str, status: str, remark: str | None) -> None:
    execute(
        "UPDATE copy SET location = %s, status = %s, remark = %s WHERE copy_id = %s",
        (location, status, remark or None, copy_id),
    )


def copy_status_counts(book_id: int) -> dict:
    rows = query_all(
        "SELECT status, COUNT(*) AS n FROM copy WHERE book_id = %s GROUP BY status", (book_id,)
    )
    return {row["status"]: row["n"] for row in rows}

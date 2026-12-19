"""读者、借阅证、读者自助查询与借阅证挂失/恢复数据访问。"""
from __future__ import annotations

from typing import Any

from app.db import call_proc, query_all, query_one, transaction


def list_readers(keyword: str = "", card_status: str = "") -> list[dict]:
    where = ["1 = 1"]
    args: list[Any] = []
    if keyword:
        like = f"%{keyword}%"
        where.append("(s.reader_no LIKE %s OR s.name LIKE %s OR s.card_no LIKE %s OR s.phone LIKE %s)")
        args.extend([like, like, like, like])
    if card_status:
        where.append("s.card_status = %s")
        args.append(card_status)
    clause = " AND ".join(where)
    return query_all(
        f"""SELECT s.*, COALESCE(f.fine_count, 0) AS fine_count,
                   COALESCE(f.total_fine, 0) AS total_fine,
                   COALESCE(f.paid_fine, 0) AS paid_fine,
                   COALESCE(f.unpaid_fine, 0) AS unpaid_fine,
                   COALESCE(f.unpaid_count, 0) AS unpaid_count
              FROM v_reader_borrow_summary s
              LEFT JOIN v_reader_fine_summary f ON f.reader_id = s.reader_id
             WHERE {clause}
             ORDER BY s.reader_id ASC""",
        args,
    )


def get_reader(reader_id: int) -> dict | None:
    return query_one(
        """SELECT s.*, COALESCE(f.fine_count, 0) AS fine_count,
                  COALESCE(f.total_fine, 0) AS total_fine,
                  COALESCE(f.paid_fine, 0) AS paid_fine,
                  COALESCE(f.unpaid_fine, 0) AS unpaid_fine,
                  COALESCE(f.unpaid_count, 0) AS unpaid_count
             FROM v_reader_borrow_summary s
             LEFT JOIN v_reader_fine_summary f ON f.reader_id = s.reader_id
            WHERE s.reader_id = %s""",
        (reader_id,),
    )


def get_reader_by_no(reader_no: str) -> dict | None:
    row = query_one("SELECT reader_id FROM reader WHERE reader_no = %s", (reader_no,))
    return get_reader(row["reader_id"]) if row else None


def get_card(card_id: int) -> dict | None:
    return query_one(
        """SELECT lc.*, r.reader_no, r.name AS reader_name
             FROM library_card lc JOIN reader r ON r.reader_id = lc.reader_id
            WHERE lc.card_id = %s""",
        (card_id,),
    )


def reader_no_exists(reader_no: str) -> bool:
    return query_one("SELECT 1 AS x FROM reader WHERE reader_no = %s", (reader_no,)) is not None


def card_no_exists(card_no: str) -> bool:
    return query_one("SELECT 1 AS x FROM library_card WHERE card_no = %s", (card_no,)) is not None


def create_reader(reader: dict, card_no: str, max_borrow: int,
                  account: dict | None = None, actor_id: int | None = None) -> int:
    """事务内创建读者、借阅证及可选登录账号。"""
    with transaction() as cur:
        cur.execute(
            """INSERT INTO reader (reader_no, name, gender, department, major, grade, phone, email)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                reader["reader_no"], reader["name"], reader.get("gender") or "U",
                reader["department"], reader["major"], reader.get("grade") or None,
                reader.get("phone") or None, reader.get("email") or None,
            ),
        )
        reader_id = cur.lastrowid
        cur.execute(
            """INSERT INTO library_card (card_no, reader_id, max_borrow, status, issued_at, expire_at)
               VALUES (%s, %s, %s, 'ACTIVE', CURDATE(), DATE_ADD(CURDATE(), INTERVAL 4 YEAR))""",
            (card_no, reader_id, max_borrow),
        )
        if account:
            cur.execute(
                """INSERT INTO app_user (username, password_hash, role, reader_id, display_name)
                   VALUES (%s, %s, 'READER', %s, %s)""",
                (account["username"], account["password_hash"], reader_id, reader["name"]),
            )
        cur.execute(
            """INSERT INTO audit_log (actor_id, action, target_type, target_id, detail)
               VALUES (%s, 'CREATE_READER', 'reader', %s, %s)""",
            (actor_id, str(reader_id),
             f"创建读者 {reader['name']}（{reader['reader_no']}），借阅证 {card_no}"),
        )
    return reader_id


def update_reader(reader_id: int, data: dict) -> None:
    with transaction() as cur:
        cur.execute(
            """UPDATE reader
                  SET name = %s, gender = %s, department = %s, major = %s,
                      grade = %s, phone = %s, email = %s
                WHERE reader_id = %s""",
            (
                data["name"], data.get("gender") or "U", data["department"], data["major"],
                data.get("grade") or None, data.get("phone") or None,
                data.get("email") or None, reader_id,
            ),
        )
        cur.execute(
            """INSERT INTO audit_log (actor_id, action, target_type, target_id, detail)
               VALUES (%s, 'UPDATE_READER', 'reader', %s, %s)""",
            (data.get("actor_id"), str(reader_id), f"修改读者 {data['name']} 的基本信息"),
        )


def update_max_borrow(card_id: int, max_borrow: int, actor_id: int | None) -> None:
    with transaction() as cur:
        cur.execute(
            "UPDATE library_card SET max_borrow = %s WHERE card_id = %s",
            (max_borrow, card_id),
        )
        cur.execute(
            """INSERT INTO audit_log (actor_id, action, target_type, target_id, detail)
               VALUES (%s, 'UPDATE_CARD_LIMIT', 'library_card', %s, %s)""",
            (actor_id, str(card_id), f"调整可借上限为 {max_borrow} 册"),
        )


def list_active_loans(reader_id: int) -> list[dict]:
    return query_all(
        "SELECT * FROM v_active_loan WHERE reader_id = %s ORDER BY due_date ASC, loan_id ASC",
        (reader_id,),
    )


def loan_history(reader_id: int, limit: int = 100) -> list[dict]:
    return query_all(
        """SELECT * FROM v_loan_history WHERE reader_id = %s
            ORDER BY borrow_date DESC, loan_id DESC LIMIT %s""",
        (reader_id, limit),
    )


def list_fines(reader_id: int) -> list[dict]:
    return query_all(
        """SELECT f.fine_id, f.loan_id, f.fine_type, f.amount, f.status, f.created_at,
                  f.paid_at, f.remark, b.title AS book_title, cp.barcode, l.due_date, l.return_date
             FROM fine f
             JOIN loan l ON f.loan_id = l.loan_id
             JOIN copy cp ON l.copy_id = cp.copy_id
             JOIN book b ON cp.book_id = b.book_id
            WHERE f.reader_id = %s
            ORDER BY (f.status = 'UNPAID') DESC, f.created_at DESC""",
        (reader_id,),
    )


def list_reservations(reader_id: int) -> list[dict]:
    return query_all(
        """SELECT * FROM v_reservation_queue WHERE reader_id = %s
            ORDER BY FIELD(status, 'READY', 'WAITING', 'FULFILLED', 'CANCELLED', 'EXPIRED'),
                     reserved_at DESC""",
        (reader_id,),
    )


def list_notifications(reader_id: int, limit: int = 12) -> list[dict]:
    return query_all(
        """SELECT * FROM notification WHERE reader_id = %s
            ORDER BY created_at DESC, notification_id DESC LIMIT %s""",
        (reader_id, limit),
    )


def unread_notification_count(reader_id: int) -> int:
    return query_one(
        "SELECT COUNT(*) AS n FROM notification WHERE reader_id = %s AND is_read = 0",
        (reader_id,),
    )["n"]


def mark_notifications_read(reader_id: int) -> None:
    with transaction() as cur:
        cur.execute(
            "UPDATE notification SET is_read = 1 WHERE reader_id = %s AND is_read = 0",
            (reader_id,),
        )


def report_card_lost(card_id: int, actor_id: int | None) -> None:
    call_proc("sp_report_card_lost", (card_id, actor_id))


def restore_card(card_id: int, actor_id: int | None, remark: str = "") -> None:
    call_proc("sp_restore_card", (card_id, actor_id, remark))

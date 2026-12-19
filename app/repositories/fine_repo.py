"""罚款单数据访问。"""
from __future__ import annotations

from typing import Any

from app.db import call_proc, query_all, query_one


def list_fines(status: str = "", keyword: str = "") -> list[dict]:
    where = ["1 = 1"]
    args: list[Any] = []
    if status:
        where.append("f.status = %s")
        args.append(status)
    if keyword:
        like = f"%{keyword}%"
        where.append("(r.reader_no LIKE %s OR r.name LIKE %s OR b.title LIKE %s OR cp.barcode LIKE %s)")
        args.extend([like, like, like, like])
    return query_all(
        f"""SELECT f.fine_id, f.loan_id, f.reader_id, r.reader_no, r.name AS reader_name,
                   r.department, f.fine_type, f.amount, f.status, f.created_at, f.paid_at,
                   f.remark, b.title AS book_title, cp.barcode, l.due_date, l.return_date,
                   payer.display_name AS paid_by_name
              FROM fine f
              JOIN reader r ON f.reader_id = r.reader_id
              JOIN loan l ON f.loan_id = l.loan_id
              JOIN copy cp ON l.copy_id = cp.copy_id
              JOIN book b ON cp.book_id = b.book_id
              LEFT JOIN app_user payer ON f.paid_by = payer.user_id
             WHERE {' AND '.join(where)}
             ORDER BY (f.status = 'UNPAID') DESC, f.created_at DESC, f.fine_id DESC""",
        args,
    )


def get_fine(fine_id: int) -> dict | None:
    rows = [row for row in list_fines() if row["fine_id"] == fine_id]
    return rows[0] if rows else None


def pay_fine(fine_id: int, actor_id: int | None):
    out = call_proc("sp_pay_fine", (fine_id, actor_id), out_count=1)
    return out[0]


def fine_stats() -> dict:
    return query_one(
        """SELECT COALESCE(SUM(status = 'UNPAID'), 0) AS unpaid_count,
                  COALESCE(SUM(CASE WHEN status = 'UNPAID' THEN amount ELSE 0 END), 0) AS unpaid_amount,
                  COALESCE(SUM(CASE WHEN status = 'PAID' THEN amount ELSE 0 END), 0) AS paid_amount,
                  COUNT(*) AS total_count
             FROM fine"""
    )

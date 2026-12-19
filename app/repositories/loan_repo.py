"""借阅记录与核心流通操作（调用存储过程）数据访问。"""
from __future__ import annotations

from typing import Any

from app.db import call_proc, query_all, query_one


def list_active(keyword: str = "", overdue_only: bool = False) -> list[dict]:
    where = ["1 = 1"]
    args: list[Any] = []
    if keyword:
        like = f"%{keyword}%"
        where.append("(reader_no LIKE %s OR reader_name LIKE %s OR card_no LIKE %s "
                     "OR barcode LIKE %s OR title LIKE %s)")
        args.extend([like, like, like, like, like])
    if overdue_only:
        where.append("due_date < CURDATE()")
    return query_all(
        f"""SELECT * FROM v_active_loan WHERE {' AND '.join(where)}
             ORDER BY (due_date < CURDATE()) DESC, due_date ASC, loan_id ASC""",
        args,
    )


def list_history(keyword: str = "", status: str = "", limit: int = 200) -> list[dict]:
    where = ["1 = 1"]
    args: list[Any] = []
    if keyword:
        like = f"%{keyword}%"
        where.append("(reader_no LIKE %s OR reader_name LIKE %s OR barcode LIKE %s OR title LIKE %s)")
        args.extend([like, like, like, like])
    if status:
        where.append("status = %s")
        args.append(status)
    args.append(limit)
    return query_all(
        f"""SELECT * FROM v_loan_history WHERE {' AND '.join(where)}
             ORDER BY borrow_date DESC, loan_id DESC LIMIT %s""",
        args,
    )


def get_loan(loan_id: int) -> dict | None:
    return query_one("SELECT * FROM v_loan_history WHERE loan_id = %s", (loan_id,))


def borrow_book(reader_id: int, barcode: str, actor_id: int | None) -> int:
    out = call_proc("sp_borrow_book", (reader_id, barcode, actor_id), out_count=1)
    return int(out[0])


def return_book(barcode: str, actor_id: int | None) -> dict:
    out = call_proc("sp_return_book", (barcode, actor_id), out_count=3)
    return {"loan_id": int(out[0]), "overdue_days": int(out[1]), "fine_amount": out[2]}


def renew_loan(loan_id: int, actor_reader_id: int | None, actor_id: int | None) -> None:
    call_proc("sp_renew_loan", (loan_id, actor_reader_id, actor_id))


def report_loss(loan_id: int, actor_id: int | None, remark: str) -> dict:
    out = call_proc("sp_report_loss", (loan_id, actor_id, remark), out_count=2)
    return {"compensation": out[0], "overdue_fine": out[1]}

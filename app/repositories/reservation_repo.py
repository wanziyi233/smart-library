"""预约队列数据访问与预约操作。"""
from __future__ import annotations

from app.db import call_proc, query_all, query_one


def list_queue(book_id: int | None = None, status: str = "") -> list[dict]:
    where = ["1 = 1"]
    args: list = []
    if book_id:
        where.append("book_id = %s")
        args.append(book_id)
    if status:
        where.append("status = %s")
        args.append(status)
    return query_all(
        f"""SELECT * FROM v_reservation_queue WHERE {' AND '.join(where)}
             ORDER BY FIELD(status, 'READY', 'WAITING', 'FULFILLED', 'CANCELLED', 'EXPIRED'),
                      book_id ASC, queue_no ASC""",
        args,
    )


def get_reservation(reservation_id: int) -> dict | None:
    return query_one("SELECT * FROM v_reservation_queue WHERE reservation_id = %s", (reservation_id,))


def active_for_book(book_id: int) -> list[dict]:
    return query_all(
        """SELECT * FROM v_reservation_queue
            WHERE book_id = %s AND status IN ('WAITING', 'READY') ORDER BY queue_no""",
        (book_id,),
    )


def reserve_book(reader_id: int, book_id: int, actor_id: int | None) -> int:
    out = call_proc("sp_reserve_book", (reader_id, book_id, actor_id), out_count=1)
    return int(out[0])


def cancel_reservation(reservation_id: int, actor_reader_id: int | None, actor_id: int | None) -> None:
    call_proc("sp_cancel_reservation", (reservation_id, actor_reader_id, actor_id))


def expire_reservations(actor_id: int | None = None) -> int:
    out = call_proc("sp_expire_reservations", (actor_id,), out_count=1)
    return int(out[0] or 0)

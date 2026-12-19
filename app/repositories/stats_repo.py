"""统计报表数据访问。"""
from __future__ import annotations

from app.db import query_all, query_one


def overview() -> dict:
    return query_one(
        """SELECT
             (SELECT COUNT(*) FROM book) AS book_titles,
             (SELECT COUNT(*) FROM copy) AS copies_total,
             (SELECT COUNT(*) FROM copy WHERE status = 'AVAILABLE') AS copies_available,
             (SELECT COUNT(*) FROM copy WHERE status = 'BORROWED') AS copies_borrowed,
             (SELECT COUNT(*) FROM copy WHERE status = 'RESERVED') AS copies_reserved,
             (SELECT COUNT(*) FROM copy WHERE status = 'LOST') AS copies_lost,
             (SELECT COUNT(*) FROM reader) AS readers_total,
             (SELECT COUNT(*) FROM library_card WHERE status = 'ACTIVE') AS cards_active,
             (SELECT COUNT(*) FROM loan WHERE status = 'BORROWED') AS active_loans,
             (SELECT COUNT(*) FROM loan WHERE status = 'BORROWED' AND due_date < CURDATE()) AS overdue_loans,
             (SELECT COUNT(*) FROM reservation WHERE status = 'WAITING') AS waiting_reservations,
             (SELECT COUNT(*) FROM reservation WHERE status = 'READY') AS ready_reservations,
             (SELECT COUNT(*) FROM fine WHERE status = 'UNPAID') AS unpaid_fines,
             (SELECT COALESCE(SUM(amount), 0.00) FROM fine WHERE status = 'UNPAID') AS unpaid_amount,
             (SELECT COALESCE(SUM(amount), 0.00) FROM fine WHERE status = 'PAID') AS paid_amount,
             (SELECT COALESCE(SUM(price * total_copies), 0.00) FROM book) AS inventory_value"""
    )


def category_inventory() -> list[dict]:
    return query_all(
        """SELECT c.category_id, c.name AS category_name, COUNT(b.book_id) AS title_count,
                  COALESCE(SUM(b.total_copies), 0) AS total_copies,
                  COALESCE(SUM(b.available_count), 0) AS available_copies
             FROM category c LEFT JOIN book b ON b.category_id = c.category_id
            GROUP BY c.category_id, c.name ORDER BY total_copies DESC, c.category_id"""
    )


def top_books(limit: int = 8) -> list[dict]:
    return query_all(
        """SELECT * FROM v_book_borrow_rank
            ORDER BY borrow_count DESC, available_count DESC, book_id ASC LIMIT %s""",
        (limit,),
    )


def top_readers(limit: int = 8) -> list[dict]:
    return query_all(
        """SELECT s.reader_id, s.reader_no, s.name, s.department, s.major,
                  s.total_borrow_count, s.active_borrow_count, s.overdue_active_count,
                  s.lost_count, COALESCE(f.total_fine, 0) AS total_fine,
                  COALESCE(f.unpaid_fine, 0) AS unpaid_fine
             FROM v_reader_borrow_summary s
             LEFT JOIN v_reader_fine_summary f ON f.reader_id = s.reader_id
            ORDER BY s.total_borrow_count DESC, total_fine DESC, s.reader_id ASC
            LIMIT %s""",
        (limit,),
    )


def monthly_stats() -> list[dict]:
    return query_all("SELECT * FROM v_monthly_borrow_stats ORDER BY stat_month ASC")


def copy_status_counts() -> list[dict]:
    return query_all(
        """SELECT status, COUNT(*) AS n FROM copy GROUP BY status
            ORDER BY FIELD(status, 'AVAILABLE', 'BORROWED', 'RESERVED', 'DAMAGED', 'LOST', 'WITHDRAWN')"""
    )


def fine_type_stats() -> list[dict]:
    return query_all(
        """SELECT fine_type,
                  COUNT(*) AS total_count,
                  COALESCE(SUM(amount), 0.00) AS total_amount,
                  COALESCE(SUM(CASE WHEN status = 'UNPAID' THEN amount ELSE 0 END), 0.00) AS unpaid_amount,
                  COALESCE(SUM(status = 'PAID'), 0) AS paid_count
             FROM fine GROUP BY fine_type ORDER BY FIELD(fine_type, 'OVERDUE', 'LOST', 'DAMAGE')"""
    )


def reservation_status_counts() -> list[dict]:
    return query_all(
        """SELECT status, COUNT(*) AS n FROM reservation GROUP BY status
            ORDER BY FIELD(status, 'READY', 'WAITING', 'FULFILLED', 'CANCELLED', 'EXPIRED')"""
    )


def recent_loans(limit: int = 6) -> list[dict]:
    return query_all(
        "SELECT * FROM v_loan_history ORDER BY created_at DESC, loan_id DESC LIMIT %s", (limit,)
    )

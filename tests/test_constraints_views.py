"""完整性约束、触发器汇总一致性、视图与统计口径测试。"""
from __future__ import annotations

from decimal import Decimal

import pymysql
import pytest

from conftest import fetchone, fetchall


def test_denormalized_counts_match_copy_truth():
    mismatches = fetchall(
        """SELECT b.book_id, b.total_copies, b.available_count,
                  (SELECT COUNT(*) FROM copy c WHERE c.book_id = b.book_id) AS real_total,
                  (SELECT COUNT(*) FROM copy c WHERE c.book_id = b.book_id AND c.status = 'AVAILABLE') AS real_available
             FROM book b"""
    )
    assert len(mismatches) == 12
    for row in mismatches:
        assert row["total_copies"] == row["real_total"], row
        assert row["available_count"] == row["real_available"], row
    totals = fetchone("SELECT SUM(total_copies) AS t, SUM(available_count) AS a FROM book")
    assert totals["t"] == 23 and totals["a"] == 15


def test_copy_triggers_maintain_counts_in_transaction(db):
    db.begin()
    try:
        with db.cursor() as cur:
            cur.execute("SELECT available_count FROM book WHERE book_id = 1")
            before = cur.fetchone()["available_count"]
            cur.execute("UPDATE copy SET status = 'DAMAGED' WHERE barcode = 'LIB0002'")
            cur.execute("SELECT available_count, total_copies FROM book WHERE book_id = 1")
            after_damage = cur.fetchone()
            assert after_damage["available_count"] == before - 1 and after_damage["total_copies"] == 3
            cur.execute("UPDATE copy SET status = 'AVAILABLE' WHERE barcode = 'LIB0002'")
            cur.execute("SELECT available_count FROM book WHERE book_id = 1")
            assert cur.fetchone()["available_count"] == before
            # 新登记副本：总数与在架数同时 +1
            cur.execute("""INSERT INTO copy (barcode, book_id, location, status, acquired_at)
                           VALUES ('LIB0098', 12, 'C区2排C09', 'AVAILABLE', CURDATE())""")
            cur.execute("SELECT total_copies, available_count FROM book WHERE book_id = 12")
            book12 = cur.fetchone()
            assert book12["total_copies"] == 3 and book12["available_count"] == 3
    finally:
        db.rollback()
    assert fetchone("SELECT COUNT(*) AS n FROM copy WHERE barcode = 'LIB0098'")["n"] == 0


def test_one_active_loan_per_copy_constraint(db):
    with db.cursor() as cur:
        with pytest.raises(pymysql.err.IntegrityError) as excinfo:
            cur.execute(
                """INSERT INTO loan (copy_id, reader_id, borrow_date, due_date, status, borrowed_by)
                   VALUES (1, 2, CURDATE(), DATE_ADD(CURDATE(), INTERVAL 2 MONTH), 'BORROWED', 2)"""
            )
        assert excinfo.value.args[0] == 1062
    assert fetchone("SELECT COUNT(*) AS n FROM loan WHERE copy_id = 1 AND status = 'BORROWED'")["n"] == 1


def test_one_active_reservation_per_reader_and_book(db):
    with db.cursor() as cur:
        with pytest.raises(pymysql.err.IntegrityError) as excinfo:
            cur.execute(
                """INSERT INTO reservation (reader_id, book_id, status, queue_no)
                   VALUES (5, 3, 'WAITING', 99)"""
            )
        assert excinfo.value.args[0] == 1062
    assert fetchone("SELECT COUNT(*) AS n FROM reservation WHERE reader_id = 5 AND book_id = 3")["n"] == 1


def test_check_constraints_reject_invalid_fine(db):
    with db.cursor() as cur:
        with pytest.raises(pymysql.err.DatabaseError):
            cur.execute(
                """INSERT INTO fine (loan_id, reader_id, fine_type, amount, status, remark)
                   VALUES (1, 1, 'DAMAGE', 0.00, 'UNPAID', '非法金额测试')"""
            )
    assert fetchone("SELECT COUNT(*) AS n FROM fine WHERE fine_type = 'DAMAGE'")["n"] == 0


def test_active_loan_view_and_overdue_estimation():
    rows = fetchall("SELECT * FROM v_active_loan ORDER BY loan_id")
    assert len(rows) == 6
    first = next(r for r in rows if r["barcode"] == "LIB0001")
    assert first["overdue_days"] == 15
    assert first["estimated_fine"] == Decimal("0.30")
    normal = next(r for r in rows if r["barcode"] == "LIB0004")
    assert normal["overdue_days"] == 0 and normal["estimated_fine"] == Decimal("0.00")


def test_reservation_queue_view_ordering():
    rows = fetchall("SELECT * FROM v_reservation_queue WHERE book_id = 3 ORDER BY queue_no")
    assert [r["queue_no"] for r in rows] == [1, 2]
    assert [r["status"] for r in rows] == ["WAITING", "WAITING"]
    assert [r["queue_position"] for r in rows] == [1, 2]
    assert all(r["reader_id"] in (5, 8) for r in rows)
    ready = fetchall("SELECT * FROM v_reservation_queue WHERE status = 'READY'")
    assert len(ready) == 1 and ready[0]["book_id"] == 5 and ready[0]["copy_barcode"] == "LIB0010"


def test_stats_views_reconcile_with_base_tables():
    rank_total = fetchone("SELECT SUM(borrow_count) AS n FROM v_book_borrow_rank")["n"]
    assert rank_total == fetchone("SELECT COUNT(*) AS n FROM loan")["n"] == 9
    unpaid = fetchone("SELECT SUM(amount) AS s FROM v_unpaid_fines")["s"]
    assert unpaid == Decimal("0.04")
    reader3 = fetchone("SELECT total_borrow_count, active_borrow_count FROM v_reader_borrow_summary WHERE reader_id = 3")
    assert reader3["total_borrow_count"] == 2 and reader3["active_borrow_count"] == 2
    fine_sum = fetchone("SELECT total_fine, paid_fine, unpaid_fine FROM v_reader_fine_summary WHERE reader_id = 7")
    assert fine_sum["total_fine"] == Decimal("45.08")
    assert fine_sum["paid_fine"] == Decimal("45.08") and fine_sum["unpaid_fine"] == Decimal("0.00")
    monthly = fetchall("SELECT * FROM v_monthly_borrow_stats")
    assert sum(r["borrow_count"] for r in monthly) == 9

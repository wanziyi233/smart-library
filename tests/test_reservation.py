"""预约排队、取消顺延、保留期过期、预约副本借阅与遗失赔偿测试。"""
from __future__ import annotations

from decimal import Decimal

import pymysql
import pytest

from conftest import db_settings, execute, fetchone, fetchall, post_form


def test_reserve_requires_no_available_copy_and_no_duplicate(reader_client):
    # 有在架副本：不可预约
    page = reader_client.get("/catalog/3")
    assert page.status_code == 200
    resp = post_form(reader_client, "/circulation/reserve",
                     {"book_id": "2", "next": "/catalog/2"}, token_page="/catalog/2")
    assert "有在架副本" in resp.get_data(as_text=True)
    # 所有副本均在借：登记成功，排到第 3 位
    resp = post_form(reader_client, "/circulation/reserve",
                     {"book_id": "3", "next": "/catalog/3"}, token_page="/catalog/3")
    assert "预约登记成功" in resp.get_data(as_text=True)
    row = fetchone("""SELECT reservation_id, status, queue_no, active_reader_id, active_book_id
                        FROM reservation WHERE reader_id = 1 AND book_id = 3""")
    assert row["status"] == "WAITING" and row["queue_no"] == 3
    assert row["active_reader_id"] == 1 and row["active_book_id"] == 3
    notice = fetchone("""SELECT content FROM notification
                          WHERE reader_id = 1 AND type = 'SYSTEM' AND related_id = %s""",
                      (row["reservation_id"],))
    assert notice and "第 3 位" in notice["content"]
    # 重复预约被拒
    again = post_form(reader_client, "/circulation/reserve",
                      {"book_id": "3", "next": "/catalog/3"}, token_page="/catalog/3")
    assert "请勿重复预约" in again.get_data(as_text=True)
    assert fetchone("SELECT COUNT(*) AS n FROM reservation WHERE reader_id = 1 AND book_id = 3")["n"] == 1


def test_card_lost_cannot_reserve(staff_client):
    resp = post_form(staff_client, "/circulation/reserve",
                     {"reader_id": "6", "book_id": "3", "next": "/catalog/3"}, token_page="/catalog/3")
    assert "借阅证状态为LOST" in resp.get_data(as_text=True)


def test_cancel_ready_reservation_promotes_next(staff_client):
    post_form(staff_client, "/circulation/return", {"barcode": "LIB0006", "next": "/circulation/"},
              token_page="/circulation/")
    assert fetchone("SELECT status FROM reservation WHERE reservation_id = 1")["status"] == "READY"

    resp = post_form(staff_client, "/circulation/cancel-reservation/1",
                     {"next": "/circulation/reservations"}, token_page="/circulation/reservations")
    assert "预约已取消" in resp.get_data(as_text=True)
    first = fetchone("SELECT status FROM reservation WHERE reservation_id = 1")
    second = fetchone("SELECT status, copy_id, expires_at FROM reservation WHERE reservation_id = 2")
    copy6 = fetchone("SELECT copy_id, status FROM copy WHERE barcode = 'LIB0006'")
    assert first["status"] == "CANCELLED"
    assert second["status"] == "READY" and second["copy_id"] == copy6["copy_id"] and second["expires_at"]
    assert copy6["status"] == "RESERVED"
    assert fetchone("SELECT available_count FROM book WHERE book_id = 3")["available_count"] == 0
    notice = fetchone("""SELECT COUNT(*) AS n FROM notification
                          WHERE reader_id = 8 AND type = 'RESERVATION_READY' AND related_id = 2""")
    assert notice["n"] == 1

    # 取消最后一个 READY 预约后，副本恢复在架
    post_form(staff_client, "/circulation/cancel-reservation/2",
              {"next": "/circulation/reservations"}, token_page="/circulation/reservations")
    assert fetchone("SELECT status FROM reservation WHERE reservation_id = 2")["status"] == "CANCELLED"
    assert fetchone("SELECT status FROM copy WHERE barcode = 'LIB0006'")["status"] == "AVAILABLE"
    assert fetchone("SELECT available_count FROM book WHERE book_id = 3")["available_count"] == 1


def test_expired_ready_reservation_is_released_and_promoted(staff_client):
    post_form(staff_client, "/circulation/return", {"barcode": "LIB0006", "next": "/circulation/"},
              token_page="/circulation/")
    execute("UPDATE reservation SET expires_at = DATE_SUB(NOW(), INTERVAL 1 MINUTE) WHERE reservation_id = 1")
    # 任意登录后的 GET 请求都会触发惰性清理
    staff_client.get("/circulation/reservations")
    first = fetchone("SELECT status FROM reservation WHERE reservation_id = 1")
    second = fetchone("SELECT status, copy_id FROM reservation WHERE reservation_id = 2")
    copy6 = fetchone("SELECT copy_id, status FROM copy WHERE barcode = 'LIB0006'")
    assert first["status"] == "EXPIRED"
    assert second["status"] == "READY" and second["copy_id"] == copy6["copy_id"]
    assert copy6["status"] == "RESERVED"
    assert fetchone("SELECT available_count FROM book WHERE book_id = 3")["available_count"] == 0
    expired_notice = fetchone("""SELECT COUNT(*) AS n FROM notification
                                  WHERE reader_id = 5 AND type = 'RESERVATION_EXPIRED'""")
    assert expired_notice["n"] == 1

    # 第二位读者也过期且无人排队：副本回到在架
    execute("UPDATE reservation SET expires_at = DATE_SUB(NOW(), INTERVAL 1 MINUTE) WHERE reservation_id = 2")
    staff_client.get("/circulation/reservations")
    assert fetchone("SELECT status FROM reservation WHERE reservation_id = 2")["status"] == "EXPIRED"
    assert fetchone("SELECT status FROM copy WHERE barcode = 'LIB0006'")["status"] == "AVAILABLE"
    assert fetchone("SELECT available_count FROM book WHERE book_id = 3")["available_count"] == 1


def test_reserved_copy_only_for_owner(staff_client):
    # LIB0010 为赵雨桐（reader 4）的 READY 预约保留
    denied = post_form(staff_client, "/circulation/borrow",
                       {"reader_id": "3", "barcode": "LIB0010", "next": "/circulation/"},
                       token_page="/circulation/")
    assert "已为预约读者保留" in denied.get_data(as_text=True)
    ok = post_form(staff_client, "/circulation/borrow",
                   {"reader_id": "4", "barcode": "LIB0010", "next": "/circulation/"},
                   token_page="/circulation/")
    assert "借阅成功" in ok.get_data(as_text=True)
    res = fetchone("SELECT status, fulfilled_at FROM reservation WHERE reservation_id = 3")
    assert res["status"] == "FULFILLED" and res["fulfilled_at"] is not None
    assert fetchone("SELECT status FROM copy WHERE barcode = 'LIB0010'")["status"] == "BORROWED"
    assert fetchone("SELECT available_count FROM book WHERE book_id = 5")["available_count"] == 0


def test_borrow_when_ready_reservation_already_expired(staff_client):
    """直接调用存储过程，验证保留期在借阅瞬间过期时的分支：先释放副本再拒绝借阅。"""
    execute("UPDATE reservation SET expires_at = DATE_SUB(NOW(), INTERVAL 1 MINUTE) WHERE reservation_id = 3")
    conn = pymysql.connect(charset="utf8mb4", autocommit=True, **db_settings())
    try:
        with conn.cursor() as cur:
            with pytest.raises(Exception) as excinfo:
                cur.callproc("sp_borrow_book", (4, "LIB0010", 2, 0))
            assert "预约保留期已满" in str(excinfo.value)
    finally:
        conn.close()
    res = fetchone("SELECT status FROM reservation WHERE reservation_id = 3")
    copy10 = fetchone("SELECT copy_id, status FROM copy WHERE barcode = 'LIB0010'")
    assert res["status"] == "EXPIRED" and copy10["status"] == "AVAILABLE"
    assert fetchone("SELECT available_count FROM book WHERE book_id = 5")["available_count"] == 1
    assert fetchone("SELECT COUNT(*) AS n FROM loan WHERE copy_id = %s AND status = 'BORROWED'",
                    (copy10["copy_id"],))["n"] == 0


def test_report_loss_creates_compensation_and_overdue_fine_separately(staff_client):
    resp = post_form(staff_client, "/circulation/report-loss/1",
                     {"remark": "读者确认遗失", "next": "/circulation/"}, token_page="/circulation/")
    text = resp.get_data(as_text=True)
    assert "遗失注销完成" in text and "89.80" in text and "0.30" in text
    loan = fetchone("SELECT status, return_date, overdue_days, remark FROM loan WHERE loan_id = 1")
    assert loan["status"] == "LOST" and loan["overdue_days"] == 15 and "读者确认遗失" in loan["remark"]
    fines = fetchall("SELECT fine_type, amount, status FROM fine WHERE loan_id = 1 ORDER BY fine_type")
    assert [(f["fine_type"], f["amount"], f["status"]) for f in fines] == [
        ("OVERDUE", Decimal("0.30"), "UNPAID"), ("LOST", Decimal("89.80"), "UNPAID"),
    ]
    assert fetchone("SELECT status FROM copy WHERE barcode = 'LIB0001'")["status"] == "LOST"
    book = fetchone("SELECT total_copies, available_count FROM book WHERE book_id = 1")
    assert book["total_copies"] == 3 and book["available_count"] == 2
    # 遗失生成欠费后，读者再次借书被拒
    blocked = post_form(staff_client, "/circulation/borrow",
                        {"reader_id": "1", "barcode": "LIB0009", "next": "/circulation/"},
                        token_page="/circulation/")
    assert "存在未结清罚款" in blocked.get_data(as_text=True)


def test_report_loss_without_overdue_only_compensation(staff_client):
    resp = post_form(staff_client, "/circulation/report-loss/2",
                     {"remark": "图书丢失", "next": "/circulation/"}, token_page="/circulation/")
    text = resp.get_data(as_text=True)
    assert "139.00" in text and "0.00 元" in text
    fines = fetchall("SELECT fine_type, amount FROM fine WHERE loan_id = 2")
    assert len(fines) == 1 and fines[0]["fine_type"] == "LOST" and fines[0]["amount"] == Decimal("139.00")
    assert fetchone("SELECT status FROM copy WHERE barcode = 'LIB0004'")["status"] == "LOST"

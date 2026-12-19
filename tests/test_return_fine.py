"""还书、逾期罚款、缴费、预约到馆分配与续借规则测试。"""
from __future__ import annotations

from decimal import Decimal

from conftest import execute, fetchone, post_form


def test_return_without_overdue_has_no_fine(staff_client):
    fines_before = fetchone("SELECT COUNT(*) AS n FROM fine")["n"]
    avail_before = fetchone("SELECT available_count FROM book WHERE book_id = 2")["available_count"]
    resp = post_form(staff_client, "/circulation/return",
                     {"barcode": "LIB0004", "next": "/circulation/"}, token_page="/circulation/")
    assert "归还成功" in resp.get_data(as_text=True) and "未逾期" in resp.get_data(as_text=True)
    loan = fetchone("SELECT status, overdue_days, return_date FROM loan WHERE copy_id = 4 AND status = 'RETURNED'")
    assert loan["status"] == "RETURNED" and loan["overdue_days"] == 0 and loan["return_date"] is not None
    assert fetchone("SELECT COUNT(*) AS n FROM fine")["n"] == fines_before
    assert fetchone("SELECT status FROM copy WHERE barcode = 'LIB0004'")["status"] == "AVAILABLE"
    assert fetchone("SELECT available_count FROM book WHERE book_id = 2")["available_count"] == avail_before + 1


def test_overdue_return_generates_exact_fine(staff_client):
    resp = post_form(staff_client, "/circulation/return",
                     {"barcode": "LIB0001", "next": "/circulation/"}, token_page="/circulation/")
    text = resp.get_data(as_text=True)
    assert "逾期 15 天" in text and "0.30 元" in text
    loan = fetchone("SELECT loan_id, status, overdue_days, return_date FROM loan WHERE copy_id = 1 AND status = 'RETURNED'")
    assert loan["overdue_days"] == 15
    fine = fetchone("SELECT fine_type, amount, status, remark FROM fine WHERE loan_id = %s", (loan["loan_id"],))
    assert fine["fine_type"] == "OVERDUE" and fine["amount"] == Decimal("0.30") and fine["status"] == "UNPAID"
    assert "15 天" in fine["remark"] and "0.02" in fine["remark"]
    assert fetchone("SELECT status FROM copy WHERE barcode = 'LIB0001'")["status"] == "AVAILABLE"


def test_pay_fine_once_unlocks_borrowing(staff_client):
    # 欠费时先被拒绝
    rejected = post_form(staff_client, "/circulation/borrow",
                         {"reader_id": "2", "barcode": "LIB0009", "next": "/circulation/"},
                         token_page="/circulation/")
    assert "存在未结清罚款" in rejected.get_data(as_text=True)
    # 缴费成功
    paid = post_form(staff_client, "/circulation/pay/1", {"next": "/circulation/fines"},
                     token_page="/circulation/fines")
    assert "已缴清" in paid.get_data(as_text=True) and "0.04" in paid.get_data(as_text=True)
    fine = fetchone("SELECT status, paid_at, paid_by FROM fine WHERE fine_id = 1")
    assert fine["status"] == "PAID" and fine["paid_at"] is not None and fine["paid_by"] == 2
    # 缴费后可借
    ok = post_form(staff_client, "/circulation/borrow",
                   {"reader_id": "2", "barcode": "LIB0009", "next": "/circulation/"},
                   token_page="/circulation/")
    assert "借阅成功" in ok.get_data(as_text=True)
    # 重复缴费被拒且不产生第二条缴费流水
    again = post_form(staff_client, "/circulation/pay/1", {"next": "/circulation/fines"},
                      token_page="/circulation/fines")
    assert "无需重复缴纳" in again.get_data(as_text=True)
    assert fetchone("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'PAY_FINE' AND target_id = '1'")["n"] == 1


def test_return_assigns_copy_to_first_reservation(staff_client):
    resp = post_form(staff_client, "/circulation/return",
                     {"barcode": "LIB0006", "next": "/circulation/"}, token_page="/circulation/")
    assert "归还成功" in resp.get_data(as_text=True)
    copy = fetchone("SELECT copy_id, status FROM copy WHERE barcode = 'LIB0006'")
    assert copy["status"] == "RESERVED"
    first = fetchone("SELECT status, copy_id, expires_at FROM reservation WHERE reservation_id = 1")
    second = fetchone("SELECT status, copy_id FROM reservation WHERE reservation_id = 2")
    assert first["status"] == "READY" and first["copy_id"] == copy["copy_id"] and first["expires_at"] is not None
    assert second["status"] == "WAITING" and second["copy_id"] is None
    assert fetchone("SELECT available_count FROM book WHERE book_id = 3")["available_count"] == 0
    notice = fetchone("""SELECT COUNT(*) AS n FROM notification
                          WHERE reader_id = 5 AND type = 'RESERVATION_READY' AND related_id = 1""")
    assert notice["n"] == 1

    # 第二册归还后，应分配给队列中的第二位读者
    post_form(staff_client, "/circulation/return", {"barcode": "LIB0007", "next": "/circulation/"},
              token_page="/circulation/")
    second = fetchone("SELECT status, copy_id FROM reservation WHERE reservation_id = 2")
    copy7 = fetchone("SELECT copy_id, status FROM copy WHERE barcode = 'LIB0007'")
    assert second["status"] == "READY" and second["copy_id"] == copy7["copy_id"]
    assert copy7["status"] == "RESERVED"


def test_renew_rules_valid_overdue_reserved_and_ownership(staff_client, reader_client):
    old_due = fetchone("SELECT due_date FROM loan WHERE loan_id = 6")["due_date"]
    resp = post_form(staff_client, "/circulation/renew/6", {"next": "/circulation/"},
                     token_page="/circulation/")
    assert "续借成功" in resp.get_data(as_text=True)
    row = fetchone("""SELECT due_date, renew_count,
                             DATE_ADD(%s, INTERVAL 1 MONTH) AS expected_due
                        FROM loan WHERE loan_id = 6""", (old_due,))
    assert row["renew_count"] == 1 and str(row["due_date"]) == str(row["expected_due"])
    again = post_form(staff_client, "/circulation/renew/6", {"next": "/circulation/"},
                      token_page="/circulation/")
    assert "最多续借 1 次" in again.get_data(as_text=True)
    # 已逾期
    overdue = post_form(staff_client, "/circulation/renew/1", {"next": "/circulation/"},
                        token_page="/circulation/")
    assert "图书已逾期" in overdue.get_data(as_text=True)
    # 有他人预约
    reserved = post_form(staff_client, "/circulation/renew/3", {"next": "/circulation/"},
                         token_page="/circulation/")
    assert "已有其他读者预约" in reserved.get_data(as_text=True)
    # 读者不能续借他人的借阅记录
    other = post_form(reader_client, "/my/renew/6", {}, token_page="/my")
    assert "无权操作他人的借阅记录" in other.get_data(as_text=True)
    assert fetchone("SELECT renew_count FROM loan WHERE loan_id = 6")["renew_count"] == 1

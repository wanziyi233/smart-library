"""采编、读者建档、读者自助与系统参数配置测试。"""
from __future__ import annotations

from decimal import Decimal

from conftest import fetchone, login, post_form


def test_book_and_copy_crud_with_trigger_counts(admin_client):
    resp = post_form(admin_client, "/admin/books/new", {
        "isbn": "978-7-111-00000-1", "title": "数据库课程设计实践", "author": "课程组",
        "translator": "", "category_id": "1", "publisher_id": "2",
        "publish_date": "2026-01-01", "price": "66.50", "language": "中文",
        "summary": "用于测试采编流程的图书。",
    }, token_page="/admin/books/new")
    assert "图书书目已创建" in resp.get_data(as_text=True)
    book = fetchone("SELECT book_id, isbn, price FROM book WHERE isbn = '9787111000001'")
    assert book is not None and book["price"] == Decimal("66.50")
    book_id = book["book_id"]

    resp = post_form(admin_client, f"/admin/books/{book_id}/copies/new", {
        "barcode": "LIB0091", "location": "E区1排E01", "acquired_at": "2026-12-19", "remark": "测试副本",
    }, token_page=f"/admin/books/{book_id}/edit")
    assert "馆藏副本已登记" in resp.get_data(as_text=True)
    copy = fetchone("SELECT copy_id, status FROM copy WHERE barcode = 'LIB0091'")
    assert copy and copy["status"] == "AVAILABLE"
    counts = fetchone("SELECT total_copies, available_count FROM book WHERE book_id = %s", (book_id,))
    assert counts["total_copies"] == 1 and counts["available_count"] == 1

    # 副本改为破损：在架数量减 1，总数不变
    post_form(admin_client, f"/admin/copies/{copy['copy_id']}/edit", {
        "location": "E区1排E02", "status": "DAMAGED", "remark": "书脊破损",
    }, token_page=f"/admin/copies/{copy['copy_id']}/edit")
    counts = fetchone("SELECT total_copies, available_count FROM book WHERE book_id = %s", (book_id,))
    assert counts["total_copies"] == 1 and counts["available_count"] == 0

    # 重复条码被拒绝
    resp = post_form(admin_client, f"/admin/books/{book_id}/copies/new", {
        "barcode": "LIB0091", "location": "E区1排E03", "acquired_at": "2026-12-19",
    }, token_page=f"/admin/books/{book_id}/edit")
    assert "已存在" in resp.get_data(as_text=True)
    assert fetchone("SELECT COUNT(*) AS n FROM copy WHERE barcode = 'LIB0091'")["n"] == 1

    # 非法 ISBN 被服务层拒绝，不落库
    resp = post_form(admin_client, "/admin/books/new", {
        "isbn": "12345", "title": "非法ISBN", "author": "测试", "category_id": "1",
        "publisher_id": "1", "price": "10.00",
    }, token_page="/admin/books/new")
    assert "ISBN 必须为 10 位或 13 位数字" in resp.get_data(as_text=True)
    assert fetchone("SELECT COUNT(*) AS n FROM book WHERE title = '非法ISBN'")["n"] == 0


def test_reader_registration_with_account_and_login(app, admin_client):
    resp = post_form(admin_client, "/readers/new", {
        "reader_no": "2026011", "name": "周知远", "gender": "M", "department": "计算机学院",
        "major": "软件工程", "grade": "2026级", "phone": "13800002011",
        "email": "2026011@stu.example.edu", "max_borrow": "6",
        "create_account": "1", "account_password": "Read@20261",
    }, token_page="/readers/new")
    html = resp.get_data(as_text=True)
    assert "建档成功" in html and "C2026011" in html and "登录账号为 2026011" in html
    reader = fetchone("SELECT reader_id, name FROM reader WHERE reader_no = '2026011'")
    card = fetchone("SELECT card_no, max_borrow, status FROM library_card WHERE reader_id = %s", (reader["reader_id"],))
    assert card["card_no"] == "C2026011" and card["max_borrow"] == 6 and card["status"] == "ACTIVE"
    user = fetchone("SELECT role, reader_id FROM app_user WHERE username = '2026011'")
    assert user["role"] == "READER" and user["reader_id"] == reader["reader_id"]

    new_client = app.test_client()
    login(new_client, "2026011", "Read@20261")
    home = new_client.get("/my")
    assert home.status_code == 200 and "周知远" in home.get_data(as_text=True)

    # 重复读者编号被拒绝
    dup = post_form(admin_client, "/readers/new", {
        "reader_no": "2026011", "name": "重复读者", "department": "文学院", "major": "汉语言文学",
        "max_borrow": "5",
    }, token_page="/readers/new")
    assert "已存在" in dup.get_data(as_text=True)
    assert fetchone("SELECT COUNT(*) AS n FROM reader WHERE reader_no = '2026011'")["n"] == 1


def test_settings_change_takes_effect_without_restart(admin_client, staff_client):
    valid = {
        "loan_period_months": "3", "fine_per_day": "0.05", "max_renewals": "1",
        "renew_period_months": "1", "reservation_hold_days": "4",
        "default_borrow_limit": "5", "max_borrow_limit": "20", "lost_compensation_rate": "1.00",
    }
    resp = post_form(admin_client, "/admin/settings", valid, token_page="/admin/settings")
    assert "系统参数已保存" in resp.get_data(as_text=True)
    assert fetchone("SELECT config_value FROM system_config WHERE config_key = 'loan_period_months'")["config_value"] == "3"
    assert fetchone("SELECT config_value FROM system_config WHERE config_key = 'fine_per_day'")["config_value"] == "0.05"

    # 借期变为 3 个月
    post_form(staff_client, "/circulation/borrow",
              {"reader_id": "8", "barcode": "LIB0016", "next": "/circulation/"}, token_page="/circulation/")
    loan = fetchone("""SELECT l.borrow_date, l.due_date, DATE_ADD(l.borrow_date, INTERVAL 3 MONTH) AS exp
                         FROM loan l JOIN copy c ON c.copy_id = l.copy_id
                        WHERE c.barcode = 'LIB0016' AND l.status = 'BORROWED'""")
    assert loan["due_date"] == loan["exp"]

    # 逾期单价变为 0.05 元/天：15 天应为 0.75 元
    resp = post_form(staff_client, "/circulation/return",
                     {"barcode": "LIB0001", "next": "/circulation/"}, token_page="/circulation/")
    assert "0.75 元" in resp.get_data(as_text=True)
    fine = fetchone("SELECT amount FROM fine WHERE loan_id = 1 AND fine_type = 'OVERDUE'")
    assert fine["amount"] == Decimal("0.75")

    # 非法参数被拒绝且不修改已有配置
    bad = dict(valid, fine_per_day="-1")
    resp = post_form(admin_client, "/admin/settings", bad, token_page="/admin/settings")
    assert "应在" in resp.get_data(as_text=True)
    assert fetchone("SELECT config_value FROM system_config WHERE config_key = 'fine_per_day'")["config_value"] == "0.05"
    # 馆员不能修改系统参数
    forbid = post_form(staff_client, "/admin/settings", valid, token_page="/reports")
    assert forbid.status_code == 403


def test_reader_self_cancel_reservation_updates_queue(reader5_client):
    resp = post_form(reader5_client, "/my/cancel-reservation/1", {}, token_page="/my")
    assert "预约已取消" in resp.get_data(as_text=True)
    assert fetchone("SELECT status FROM reservation WHERE reservation_id = 1")["status"] == "CANCELLED"
    second = fetchone("SELECT * FROM v_reservation_queue WHERE reservation_id = 2")
    assert second["status"] == "WAITING" and second["queue_position"] == 1

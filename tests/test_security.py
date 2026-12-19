"""权限控制、CSRF、SQL 注入防护、XSS 转义与数据库最小权限测试。"""
from __future__ import annotations

import re

import pymysql
import pytest

from conftest import db_settings, fetchone, post_form, token_from


def test_anonymous_redirected_to_login(app):
    client = app.test_client()
    resp = client.get("/dashboard")
    assert resp.status_code == 302 and "/login" in resp.headers["Location"]
    resp = client.get("/my")
    assert resp.status_code == 302 and "/login" in resp.headers["Location"]


def test_role_boundaries(app, admin_client, staff_client, reader_client):
    assert reader_client.get("/dashboard").status_code == 403
    assert reader_client.get("/circulation/").status_code == 403
    assert reader_client.get("/readers/").status_code == 403
    assert reader_client.get("/reports").status_code == 403
    assert staff_client.get("/my").status_code == 403
    # 馆员可看报表与读者，但不能进入系统参数与审计日志
    assert staff_client.get("/reports").status_code == 200
    assert staff_client.get("/readers/").status_code == 200
    assert staff_client.get("/admin/settings").status_code == 403
    assert staff_client.get("/admin/audit").status_code == 403
    assert admin_client.get("/admin/settings").status_code == 200
    # 读者不能直接 POST 借书接口
    resp = post_form(reader_client, "/circulation/borrow",
                     {"reader_id": "1", "barcode": "LIB0002", "next": "/catalog"}, token_page="/my")
    assert resp.status_code == 403
    assert fetchone("SELECT COUNT(*) AS n FROM loan WHERE copy_id = 2 AND status = 'BORROWED'")["n"] == 0


def test_csrf_protection(app, reader_client, admin_client):
    # 缺少 Token
    assert reader_client.post("/my/notifications/read").status_code == 400
    # Token 错误
    assert reader_client.post("/my/notifications/read", data={"csrf_token": "invalid"}).status_code == 400
    # 登录表单同样受保护
    anon = app.test_client()
    assert anon.post("/login", data={"username": "admin", "password": "Admin@123"}).status_code == 400
    # 正确 Token 可正常执行
    ok = post_form(reader_client, "/my/notifications/read", {}, token_page="/my")
    assert ok.status_code == 200
    assert fetchone("SELECT COUNT(*) AS n FROM notification WHERE reader_id = 1 AND is_read = 0")["n"] == 0
    # 管理员修改参数缺少 Token 也被拦截
    assert admin_client.post("/admin/settings", data={"loan_period_months": "3"}).status_code == 400


def test_sql_injection_login_and_search_are_blocked(app, reader_client):
    client = app.test_client()
    page = client.get("/login")
    resp = client.post("/login", data={
        "username": "' OR '1'='1' -- ", "password": "anything", "csrf_token": token_from(page.get_data(as_text=True)),
    })
    assert resp.status_code == 200
    assert "用户名或密码错误" in resp.get_data(as_text=True)
    assert "数据驾驶舱" not in resp.get_data(as_text=True)

    injection = "' OR 1=1 -- "
    resp = reader_client.get("/catalog", query_string={"q": injection})
    assert resp.status_code == 200
    text = resp.get_data(as_text=True)
    assert "没有找到符合条件的图书" in text
    assert "共检索到 <strong>12</strong> 种图书" not in text


def test_xss_payload_is_escaped(reader_client):
    payload = '<script>alert("xss")</script>'
    resp = reader_client.get("/catalog", query_string={"q": payload})
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert '<script>alert("xss")</script>' not in html
    assert "&lt;script&gt;" in html


def test_passwords_are_salted_hashes_and_never_plaintext():
    rows = fetchone("SELECT password_hash FROM app_user WHERE username = 'admin'")
    assert rows["password_hash"].startswith("pbkdf2:sha256:")
    assert "Admin@123" not in rows["password_hash"]
    total = fetchone("SELECT COUNT(*) AS n FROM app_user WHERE password_hash LIKE '%@%'")["n"]
    assert total == 0


def test_reader_cannot_pay_or_cancel_others_records(reader_client):
    resp = post_form(reader_client, "/my/pay/1", {}, token_page="/my")
    assert "只能缴纳本人的罚款单" in resp.get_data(as_text=True)
    assert fetchone("SELECT status FROM fine WHERE fine_id = 1")["status"] == "UNPAID"
    resp = post_form(reader_client, "/my/cancel-reservation/1", {}, token_page="/my")
    assert "无权取消他人的预约" in resp.get_data(as_text=True)
    assert fetchone("SELECT status FROM reservation WHERE reservation_id = 1")["status"] == "WAITING"


def test_open_redirect_is_blocked(app):
    client = app.test_client()
    token = token_from(client.get("/login").get_data(as_text=True))
    resp = client.post("/login", data={
        "username": "admin", "password": "Admin@123", "csrf_token": token,
        "next": "https://evil.example.com/steal",
    })
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/dashboard")
    assert "evil.example.com" not in resp.headers["Location"]


def test_app_account_has_no_delete_privilege():
    conn = pymysql.connect(charset="utf8mb4", autocommit=True, **db_settings())
    try:
        with conn.cursor() as cur:
            with pytest.raises(pymysql.err.DatabaseError) as excinfo:
                cur.execute("DELETE FROM book WHERE book_id = 1")
            assert excinfo.value.args[0] == 1142
    finally:
        conn.close()
    assert fetchone("SELECT COUNT(*) AS n FROM book WHERE book_id = 1")["n"] == 1

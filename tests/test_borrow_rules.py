"""核心借阅规则、权限校验与并发控制测试。"""
from __future__ import annotations

import threading

import pymysql

from conftest import db_settings, execute, fetchone, post_form


def _call_borrow(reader_id: int, barcode: str, actor_id: int = 2) -> tuple[str, str]:
    conn = pymysql.connect(charset="utf8mb4", autocommit=True, **db_settings())
    try:
        with conn.cursor() as cur:
            try:
                cur.callproc("sp_borrow_book", (reader_id, barcode, actor_id, 0))
                cur.execute("SELECT @_sp_borrow_book_3 AS loan_id")
                loan_id = cur.fetchone()[0]
                return "ok", str(loan_id)
            except Exception as exc:  # noqa: BLE001
                return "err", str(exc)
    finally:
        conn.close()


def test_borrow_success_and_due_date_is_two_months(staff_client):
    before = fetchone("SELECT available_count FROM book WHERE book_id = 9")["available_count"]
    resp = post_form(staff_client, "/circulation/borrow",
                     {"reader_id": "8", "barcode": " lib0016 ", "next": "/circulation/"},
                     token_page="/circulation/")
    assert "借阅成功" in resp.get_data(as_text=True)
    loan = fetchone("""SELECT l.loan_id, l.borrow_date, l.due_date, l.status, l.borrowed_by,
                              DATE_ADD(l.borrow_date, INTERVAL 2 MONTH) AS expected_due
                         FROM loan l JOIN copy c ON c.copy_id = l.copy_id
                        WHERE c.barcode = 'LIB0016' AND l.status = 'BORROWED'""")
    assert loan is not None and loan["status"] == "BORROWED"
    assert loan["due_date"] == loan["expected_due"]
    assert loan["borrowed_by"] == 2
    copy = fetchone("SELECT status FROM copy WHERE barcode = 'LIB0016'")
    assert copy["status"] == "BORROWED"
    after = fetchone("SELECT available_count FROM book WHERE book_id = 9")["available_count"]
    assert after == before - 1
    audit = fetchone("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'BORROW' AND target_id = %s",
                     (str(loan["loan_id"]),))["n"]
    assert audit == 1


def test_unpaid_fine_blocks_borrow(staff_client):
    before = fetchone("SELECT COUNT(*) AS n FROM loan")["n"]
    resp = post_form(staff_client, "/circulation/borrow",
                     {"reader_id": "2", "barcode": "LIB0009", "next": "/circulation/"},
                     token_page="/circulation/")
    assert "存在未结清罚款" in resp.get_data(as_text=True)
    assert fetchone("SELECT COUNT(*) AS n FROM loan")["n"] == before
    assert fetchone("SELECT status FROM copy WHERE barcode = 'LIB0009'")["status"] == "AVAILABLE"


def test_borrow_limit_is_enforced(staff_client):
    # 周嘉豪（reader 7, max_borrow=3）初始已借 1 册，再借 2 册后达到上限
    for barcode in ("LIB0016", "LIB0018"):
        resp = post_form(staff_client, "/circulation/borrow",
                         {"reader_id": "7", "barcode": barcode, "next": "/circulation/"},
                         token_page="/circulation/")
        assert "借阅成功" in resp.get_data(as_text=True), barcode
    active = fetchone("SELECT COUNT(*) AS n FROM loan WHERE reader_id = 7 AND status = 'BORROWED'")["n"]
    assert active == 3
    resp = post_form(staff_client, "/circulation/borrow",
                     {"reader_id": "7", "barcode": "LIB0020", "next": "/circulation/"},
                     token_page="/circulation/")
    text = resp.get_data(as_text=True)
    assert "已达可借上限（3 册）" in text
    assert fetchone("SELECT COUNT(*) AS n FROM loan WHERE reader_id = 7 AND status = 'BORROWED'")["n"] == 3
    assert fetchone("SELECT status FROM copy WHERE barcode = 'LIB0020'")["status"] == "AVAILABLE"


def test_same_title_only_one_copy_per_reader(staff_client):
    resp = post_form(staff_client, "/circulation/borrow",
                     {"reader_id": "1", "barcode": "LIB0002", "next": "/circulation/"},
                     token_page="/circulation/")
    assert "同一书目限借一册" in resp.get_data(as_text=True)
    # 赵雨桐借《Python编程》第一册成功，再借同书第二册被拒
    resp = post_form(staff_client, "/circulation/borrow",
                     {"reader_id": "4", "barcode": "LIB0002", "next": "/circulation/"},
                     token_page="/circulation/")
    assert "借阅成功" in resp.get_data(as_text=True)
    resp = post_form(staff_client, "/circulation/borrow",
                     {"reader_id": "4", "barcode": "LIB0003", "next": "/circulation/"},
                     token_page="/circulation/")
    assert "同一书目限借一册" in resp.get_data(as_text=True)


def test_lost_card_blocks_borrow_until_restored(admin_client, staff_client):
    resp = post_form(staff_client, "/circulation/borrow",
                     {"reader_id": "6", "barcode": "LIB0022", "next": "/circulation/"},
                     token_page="/circulation/")
    assert "借阅证状态为LOST" in resp.get_data(as_text=True)
    resp = post_form(admin_client, "/readers/card/6/restore",
                     {"remark": "已补办新证", "next": "/readers/6"}, token_page="/readers/6")
    assert "已恢复正常使用" in resp.get_data(as_text=True)
    assert fetchone("SELECT status FROM library_card WHERE card_id = 6")["status"] == "ACTIVE"
    resp = post_form(staff_client, "/circulation/borrow",
                     {"reader_id": "6", "barcode": "LIB0022", "next": "/circulation/"},
                     token_page="/circulation/")
    assert "借阅成功" in resp.get_data(as_text=True)


def test_concurrent_borrow_last_copy_only_one_wins():
    """两位读者并发借同一册在架副本，行锁保证只有一人成功。"""
    barrier = threading.Barrier(2)
    results: list[tuple[str, str]] = []
    lock = threading.Lock()

    def worker(reader_id: int):
        barrier.wait()
        result = _call_borrow(reader_id, "LIB0023")
        with lock:
            results.append(result)

    threads = [threading.Thread(target=worker, args=(rid,)) for rid in (4, 8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)

    ok = [r for r in results if r[0] == "ok"]
    err = [r for r in results if r[0] == "err"]
    assert len(ok) == 1 and len(err) == 1, results
    assert "不可借阅" in err[0][1]
    assert fetchone("SELECT COUNT(*) AS n FROM loan WHERE copy_id = 23 AND status = 'BORROWED'")["n"] == 1
    assert fetchone("SELECT status FROM copy WHERE barcode = 'LIB0023'")["status"] == "BORROWED"


def test_concurrent_same_reader_cannot_exceed_limit():
    """同一读者并发借两册、上限为 1：借阅证行锁串行化，只有一笔成功。"""
    execute("""INSERT INTO reader (reader_no, name, gender, department, major, grade, phone, email)
               VALUES ('2026999', '并发测试读者', 'U', '计算机学院', '软件工程', '2026级', '13800009999', 'c@example.com')""")
    reader_id = fetchone("SELECT reader_id FROM reader WHERE reader_no = '2026999'")["reader_id"]
    execute("""INSERT INTO library_card (card_no, reader_id, max_borrow, status, issued_at, expire_at)
               VALUES ('C2026999', %s, 1, 'ACTIVE', CURDATE(), DATE_ADD(CURDATE(), INTERVAL 4 YEAR))""", (reader_id,))

    barrier = threading.Barrier(2)
    results: list[tuple[str, str]] = []
    lock = threading.Lock()

    def worker(barcode: str):
        barrier.wait()
        result = _call_borrow(reader_id, barcode)
        with lock:
            results.append(result)

    threads = [threading.Thread(target=worker, args=(code,)) for code in ("LIB0016", "LIB0018")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)

    ok = [r for r in results if r[0] == "ok"]
    err = [r for r in results if r[0] == "err"]
    assert len(ok) == 1 and len(err) == 1, results
    assert "已达可借上限（1 册）" in err[0][1]
    assert fetchone("SELECT COUNT(*) AS n FROM loan WHERE reader_id = %s AND status = 'BORROWED'",
                    (reader_id,))["n"] == 1

"""读者管理与读者自助服务。"""
from __future__ import annotations

import re

from app.repositories import reader_repo, system_repo, user_repo
from app.security import hash_password
from app.services.common import run_db
from app.services.errors import BusinessError

READER_NO_RE = re.compile(r"^[A-Za-z0-9]{4,20}$")
CARD_NO_RE = re.compile(r"^[A-Za-z0-9]{4,24}$")
PHONE_RE = re.compile(r"^[0-9+\-\s]{6,20}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
GENDERS = ("M", "F", "U")


def _clean_reader_form(form) -> dict:
    reader_no = (form.get("reader_no") or "").strip()
    if not READER_NO_RE.match(reader_no):
        raise BusinessError("读者编号应为 4—20 位字母或数字（如学号 2026010）")
    name = (form.get("name") or "").strip()
    if not (2 <= len(name) <= 50):
        raise BusinessError("姓名长度应为 2—50 个字符")
    gender = (form.get("gender") or "U").strip()
    if gender not in GENDERS:
        raise BusinessError("性别取值不合法")
    department = (form.get("department") or "").strip()
    major = (form.get("major") or "").strip()
    if not (1 <= len(department) <= 100):
        raise BusinessError("院系不能为空且不超过 100 个字符")
    if not (1 <= len(major) <= 100):
        raise BusinessError("专业不能为空且不超过 100 个字符")
    grade = (form.get("grade") or "").strip()
    phone = (form.get("phone") or "").strip()
    email = (form.get("email") or "").strip()
    if len(grade) > 20:
        raise BusinessError("年级不超过 20 个字符")
    if phone and not PHONE_RE.match(phone):
        raise BusinessError("联系电话格式不正确")
    if email and (len(email) > 100 or not EMAIL_RE.match(email)):
        raise BusinessError("电子邮箱格式不正确")
    return {
        "reader_no": reader_no, "name": name, "gender": gender,
        "department": department, "major": major, "grade": grade or None,
        "phone": phone or None, "email": email or None,
    }


def list_readers(keyword: str = "", card_status: str = "") -> list[dict]:
    if card_status not in ("ACTIVE", "LOST", "FROZEN", "CANCELLED"):
        card_status = ""
    return run_db(reader_repo.list_readers, (keyword or "").strip()[:50], card_status)


def create_reader(form, actor_id: int | None) -> dict:
    reader = _clean_reader_form(form)
    if run_db(reader_repo.reader_no_exists, reader["reader_no"]):
        raise BusinessError(f"读者编号 {reader['reader_no']} 已存在")
    card_no = (form.get("card_no") or "").strip().upper() or f"C{reader['reader_no']}".upper()
    if not CARD_NO_RE.match(card_no):
        raise BusinessError("借阅证号应为 4—24 位字母或数字")
    if run_db(reader_repo.card_no_exists, card_no):
        raise BusinessError(f"借阅证号 {card_no} 已存在")
    max_limit = run_db(system_repo.get_int, "max_borrow_limit", 20)
    default_limit = run_db(system_repo.get_int, "default_borrow_limit", 5)
    try:
        max_borrow = int(form.get("max_borrow") or default_limit)
    except (TypeError, ValueError):
        raise BusinessError("可借上限必须为整数") from None
    if not (1 <= max_borrow <= max_limit):
        raise BusinessError(f"可借上限应在 1—{max_limit} 册之间")

    account = None
    default_password_used = False
    if form.get("create_account") in ("on", "1", "true"):
        username = reader["reader_no"]
        if run_db(user_repo.username_exists, username):
            raise BusinessError(f"登录账号 {username} 已存在，请取消勾选开通账号")
        password = (form.get("account_password") or "").strip()
        if not password:
            password = "Reader@123"
            default_password_used = True
        if len(password) < 8 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
            raise BusinessError("读者账号初始密码至少 8 位，且需同时包含字母和数字")
        account = {"username": username, "password_hash": hash_password(password)}

    reader_id = run_db(reader_repo.create_reader, reader, card_no, max_borrow, account, actor_id)
    msg = f"读者 {reader['name']}（{reader['reader_no']}）建档成功，借阅证号 {card_no}，可借 {max_borrow} 册。"
    if account:
        msg += f" 登录账号为 {account['username']}。"
        if default_password_used:
            msg += " 初始密码为 Reader@123，请提醒读者尽快修改。"
    return {"reader_id": reader_id, "card_no": card_no, "message": msg}


def update_reader(reader_id: int, form, actor_id: int | None) -> dict:
    existing = run_db(reader_repo.get_reader, reader_id)
    if not existing:
        raise BusinessError("读者不存在")
    data = _clean_reader_form(form)
    if data["reader_no"] != existing["reader_no"]:
        raise BusinessError("读者编号创建后不可修改")
    data["actor_id"] = actor_id
    run_db(reader_repo.update_reader, reader_id, data)
    return {"message": f"读者 {data['name']} 的基本信息已更新。"}


def change_borrow_limit(reader_id: int, card_id: int, raw_limit, actor_id: int | None) -> dict:
    existing = run_db(reader_repo.get_reader, reader_id)
    if not existing or existing["card_id"] != card_id:
        raise BusinessError("读者与借阅证不匹配")
    max_limit = run_db(system_repo.get_int, "max_borrow_limit", 20)
    try:
        limit = int(raw_limit)
    except (TypeError, ValueError):
        raise BusinessError("可借上限必须为整数") from None
    if not (1 <= limit <= max_limit):
        raise BusinessError(f"可借上限应在 1—{max_limit} 册之间")
    run_db(reader_repo.update_max_borrow, card_id, limit, actor_id)
    return {"message": f"已将 {existing['name']} 的可借上限调整为 {limit} 册。"}


def get_reader_page(reader_id: int) -> dict | None:
    reader = run_db(reader_repo.get_reader, reader_id)
    if not reader:
        return None
    return {
        "reader": reader,
        "active_loans": run_db(reader_repo.list_active_loans, reader_id),
        "history": run_db(reader_repo.loan_history, reader_id, 50),
        "fines": run_db(reader_repo.list_fines, reader_id),
        "reservations": run_db(reader_repo.list_reservations, reader_id),
        "notifications": run_db(reader_repo.list_notifications, reader_id, 8),
    }


def reader_self_data(reader_id: int) -> dict | None:
    reader = run_db(reader_repo.get_reader, reader_id)
    if not reader:
        return None
    active = run_db(reader_repo.list_active_loans, reader_id)
    fines = run_db(reader_repo.list_fines, reader_id)
    reservations = run_db(reader_repo.list_reservations, reader_id)
    history = run_db(reader_repo.loan_history, reader_id, 30)
    notifications = run_db(reader_repo.list_notifications, reader_id, 10)
    overdue_active = sum(1 for loan in active if loan["overdue_days"] > 0)
    return {
        "reader": reader, "active_loans": active, "fines": fines,
        "reservations": reservations, "history": history,
        "notifications": notifications,
        "overdue_active": overdue_active,
        "unpaid_count": sum(1 for f in fines if f["status"] == "UNPAID"),
        "fine_per_day": run_db(system_repo.get_config, "fine_per_day"),
    }


def mark_notifications_read(reader_id: int) -> None:
    run_db(reader_repo.mark_notifications_read, reader_id)

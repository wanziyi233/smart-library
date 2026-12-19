"""流通服务：借书、还书、续借、预约、缴费、遗失与借阅证状态管理。"""
from __future__ import annotations

from app.repositories import fine_repo, loan_repo, reader_repo, reservation_repo
from app.services.common import run_db
from app.services.errors import BusinessError


def _positive_int(value, label: str) -> int:
    try:
        num = int(value)
    except (TypeError, ValueError):
        raise BusinessError(f"{label}参数不正确") from None
    if num <= 0:
        raise BusinessError(f"{label}参数不正确")
    return num


def expire_stale(actor_id: int | None = None) -> int:
    """释放超过保留期的预约；由请求前置钩子与相关页面调用。"""
    return run_db(reservation_repo.expire_reservations, actor_id)


def borrow_book(reader_id: int | str, barcode: str, actor_id: int | None) -> dict:
    reader_id = _positive_int(reader_id, "读者")
    barcode = (barcode or "").strip().upper()
    if not barcode:
        raise BusinessError("请输入或扫描馆藏条码")
    loan_id = run_db(loan_repo.borrow_book, reader_id, barcode, actor_id)
    loan = run_db(loan_repo.get_loan, loan_id)
    due = loan["due_date"].strftime("%Y-%m-%d") if loan else ""
    return {
        "loan_id": loan_id, "loan": loan,
        "message": f"借阅成功：借阅单 #{loan_id}，应还日期 {due}。请提醒读者按时归还。",
    }


def return_book(barcode: str, actor_id: int | None) -> dict:
    barcode = (barcode or "").strip().upper()
    if not barcode:
        raise BusinessError("请输入或扫描馆藏条码")
    result = run_db(loan_repo.return_book, barcode, actor_id)
    if result["overdue_days"] > 0:
        msg = (f"归还成功：借阅单 #{result['loan_id']}，逾期 {result['overdue_days']} 天，"
               f"产生罚款 {result['fine_amount']:.2f} 元，请提醒读者缴纳。")
    else:
        msg = f"归还成功：借阅单 #{result['loan_id']}，未逾期，无罚款。"
    result["message"] = msg
    return result


def renew_loan(loan_id: int | str, actor_id: int | None,
               actor_reader_id: int | None = None) -> dict:
    loan_id = _positive_int(loan_id, "借阅记录")
    run_db(loan_repo.renew_loan, loan_id, actor_reader_id, actor_id)
    loan = run_db(loan_repo.get_loan, loan_id)
    due = loan["due_date"].strftime("%Y-%m-%d") if loan else ""
    return {"loan": loan, "message": f"续借成功：借阅单 #{loan_id} 新的应还日期为 {due}。"}


def report_loss(loan_id: int | str, remark: str, actor_id: int | None) -> dict:
    loan_id = _positive_int(loan_id, "借阅记录")
    remark = (remark or "").strip()
    if not remark:
        raise BusinessError("请填写遗失情况说明")
    if len(remark) > 200:
        raise BusinessError("遗失说明不超过 200 个字符")
    result = run_db(loan_repo.report_loss, loan_id, actor_id, remark)
    msg = (f"遗失注销完成：赔偿金 {result['compensation']:.2f} 元，"
           f"逾期罚款 {result['overdue_fine']:.2f} 元，均已生成未缴罚款单。")
    result["message"] = msg
    return result


def pay_fine(fine_id: int | str, actor_id: int | None,
             owner_reader_id: int | None = None) -> dict:
    fine_id = _positive_int(fine_id, "罚款单")
    fine = run_db(fine_repo.get_fine, fine_id)
    if not fine:
        raise BusinessError("罚款单不存在")
    if owner_reader_id is not None and fine["reader_id"] != owner_reader_id:
        raise BusinessError("您只能缴纳本人的罚款单")
    amount = run_db(fine_repo.pay_fine, fine_id, actor_id)
    return {
        "fine_id": fine_id, "amount": amount, "reader_id": fine["reader_id"],
        "message": f"罚款单 #{fine_id} 已缴清，实收 {amount:.2f} 元。",
    }


def reserve_book(reader_id: int | str, book_id: int | str, actor_id: int | None) -> dict:
    reader_id = _positive_int(reader_id, "读者")
    book_id = _positive_int(book_id, "图书")
    reservation_id = run_db(reservation_repo.reserve_book, reader_id, book_id, actor_id)
    return {
        "reservation_id": reservation_id,
        "message": "预约登记成功。到馆后系统会通知您，请在保留期内及时借阅。",
    }


def cancel_reservation(reservation_id: int | str, actor_reader_id: int | None,
                       actor_id: int | None) -> dict:
    reservation_id = _positive_int(reservation_id, "预约单")
    run_db(reservation_repo.cancel_reservation, reservation_id, actor_reader_id, actor_id)
    return {"message": "预约已取消；若该副本已到馆，将自动顺延给下一位读者。"}


def report_card_lost(card_id: int | str, actor_id: int | None) -> dict:
    card_id = _positive_int(card_id, "借阅证")
    card = run_db(reader_repo.get_card, card_id)
    if not card:
        raise BusinessError("借阅证不存在")
    run_db(reader_repo.report_card_lost, card_id, actor_id)
    return {"message": f"借阅证 {card['card_no']}（{card['reader_name']}）已挂失，挂失期间不能借书和预约。"}


def restore_card(card_id: int | str, remark: str, actor_id: int | None) -> dict:
    card_id = _positive_int(card_id, "借阅证")
    card = run_db(reader_repo.get_card, card_id)
    if not card:
        raise BusinessError("借阅证不存在")
    remark = (remark or "").strip()[:200]
    run_db(reader_repo.restore_card, card_id, actor_id, remark)
    return {"message": f"借阅证 {card['card_no']}（{card['reader_name']}）已恢复正常使用。"}

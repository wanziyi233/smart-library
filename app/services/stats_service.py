"""统计分析与驾驶舱数据组装服务。"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.repositories import stats_repo
from app.services.common import run_db


def _f(value) -> float:
    if isinstance(value, Decimal):
        return float(value)
    return float(value or 0)


def _month_series(count: int) -> list[dict]:
    today = date.today()
    months = []
    for offset in range(count - 1, -1, -1):
        year, month = today.year, today.month - offset
        while month <= 0:
            month += 12
            year -= 1
        key = f"{year:04d}-{month:02d}"
        months.append({"key": key, "label": f"{month}月", "count": 0, "borrower_count": 0,
                       "returned_count": 0, "overdue_count": 0})
    return months


def _fill_months(count: int) -> list[dict]:
    months = _month_series(count)
    lookup = {m["key"]: m for m in months}
    for row in run_db(stats_repo.monthly_stats):
        key = str(row["stat_month"])
        if key in lookup:
            target = lookup[key]
            target["count"] = int(row["borrow_count"] or 0)
            target["borrower_count"] = int(row["borrower_count"] or 0)
            target["returned_count"] = int(row["returned_count"] or 0)
            target["overdue_count"] = int(row["overdue_count"] or 0)
    max_count = max((m["count"] for m in months), default=0) or 1
    for m in months:
        m["pct"] = round(m["count"] / max_count * 100, 1) if max_count else 0
    return months


def dashboard_data() -> dict:
    overview = run_db(stats_repo.overview)
    for key in ("unpaid_amount", "paid_amount", "inventory_value"):
        overview[key] = _f(overview.get(key))
    categories = run_db(stats_repo.category_inventory)
    total_copies = sum(int(c["total_copies"] or 0) for c in categories) or 1
    max_cat = max((int(c["total_copies"] or 0) for c in categories), default=0) or 1
    for c in categories:
        c["share"] = round(int(c["total_copies"] or 0) / total_copies * 100, 1)
        c["bar_pct"] = round(int(c["total_copies"] or 0) / max_cat * 100, 1)
    top_books = run_db(stats_repo.top_books, 7)
    max_borrow = max((int(b["borrow_count"] or 0) for b in top_books), default=0) or 1
    for b in top_books:
        b["bar_pct"] = round(int(b["borrow_count"] or 0) / max_borrow * 100, 1)
    months = _fill_months(6)
    recent = run_db(stats_repo.recent_loans, 6)
    return {
        "overview": overview, "categories": categories, "top_books": top_books,
        "months": months, "recent_loans": recent,
        "monthly_total": sum(m["count"] for m in months),
        "active_rate": round(overview["copies_borrowed"] / (overview["copies_total"] or 1) * 100, 1),
        "available_rate": round(overview["copies_available"] / (overview["copies_total"] or 1) * 100, 1),
    }


def report_data() -> dict:
    overview = run_db(stats_repo.overview)
    for key in ("unpaid_amount", "paid_amount", "inventory_value"):
        overview[key] = _f(overview.get(key))
    categories = run_db(stats_repo.category_inventory)
    max_cat = max((int(c["total_copies"] or 0) for c in categories), default=0) or 1
    for c in categories:
        c["bar_pct"] = round(int(c["total_copies"] or 0) / max_cat * 100, 1)
    top_books = run_db(stats_repo.top_books, 10)
    max_borrow = max((int(b["borrow_count"] or 0) for b in top_books), default=0) or 1
    for b in top_books:
        b["bar_pct"] = round(int(b["borrow_count"] or 0) / max_borrow * 100, 1)
    top_readers = run_db(stats_repo.top_readers, 10)
    for r in top_readers:
        r["total_fine"] = _f(r["total_fine"])
        r["unpaid_fine"] = _f(r["unpaid_fine"])
    fines_by_type = run_db(stats_repo.fine_type_stats)
    for f in fines_by_type:
        f["total_amount"] = _f(f["total_amount"])
        f["unpaid_amount"] = _f(f["unpaid_amount"])
    copy_status = run_db(stats_repo.copy_status_counts)
    total_copies = sum(int(c["n"]) for c in copy_status) or 1
    for c in copy_status:
        c["pct"] = round(int(c["n"]) / total_copies * 100, 1)
    return {
        "overview": overview,
        "categories": categories,
        "top_books": top_books,
        "top_readers": top_readers,
        "fines_by_type": fines_by_type,
        "copy_status": copy_status,
        "reservation_status": run_db(stats_repo.reservation_status_counts),
        "months": _fill_months(12),
        "monthly_total": sum(m["count"] for m in _fill_months(12)),
    }

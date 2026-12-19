"""系统配置参数管理服务。"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from app.repositories import system_repo
from app.services.common import run_db
from app.services.errors import BusinessError

# 参数键 -> (中文名, 类型, 最小值, 最大值)
SETTING_RULES = {
    "loan_period_months": ("借期（自然月）", "int", 1, 6),
    "fine_per_day": ("逾期罚款标准（元/天/册）", "decimal", Decimal("0.00"), Decimal("10.00")),
    "max_renewals": ("最大续借次数", "int", 0, 5),
    "renew_period_months": ("每次续借延长月数", "int", 1, 6),
    "reservation_hold_days": ("预约到馆保留天数", "int", 1, 14),
    "default_borrow_limit": ("新证默认可借上限", "int", 1, 20),
    "max_borrow_limit": ("可借上限最大值", "int", 1, 30),
    "lost_compensation_rate": ("遗失赔偿系数", "decimal", Decimal("0.50"), Decimal("3.00")),
}
SETTING_UNITS = {
    "loan_period_months": "个月", "fine_per_day": "元/天", "max_renewals": "次",
    "renew_period_months": "个月", "reservation_hold_days": "天",
    "default_borrow_limit": "册", "max_borrow_limit": "册", "lost_compensation_rate": "倍",
}


def list_settings() -> list[dict]:
    rows = run_db(system_repo.list_configs)
    for row in rows:
        rule = SETTING_RULES.get(row["config_key"])
        row["label"] = rule[0] if rule else row["config_key"]
        row["min"] = str(rule[2]) if rule else ""
        row["max"] = str(rule[3]) if rule else ""
        row["unit"] = SETTING_UNITS.get(row["config_key"], "")
    return rows


def update_settings(form, actor_id: int | None) -> dict:
    values: dict[str, str] = {}
    display: list[str] = []
    for key, (label, kind, low, high) in SETTING_RULES.items():
        raw = (form.get(key) or "").strip()
        if raw == "":
            raise BusinessError(f"请填写“{label}”")
        try:
            value = Decimal(raw) if kind == "decimal" else int(raw)
        except (InvalidOperation, ValueError):
            raise BusinessError(f"“{label}”格式不正确") from None
        if value < low or value > high:
            raise BusinessError(f"“{label}”应在 {low}—{high} 之间")
        if kind == "decimal":
            value = Decimal(value).quantize(Decimal("0.01"))
            values[key] = f"{value:.2f}"
        else:
            values[key] = str(value)
        display.append(f"{label}={values[key]}")
    if int(values["max_borrow_limit"]) < int(values["default_borrow_limit"]):
        raise BusinessError("“可借上限最大值”不能小于“新证默认可借上限”")
    run_db(system_repo.update_configs, values, actor_id, "；".join(display))
    return {"message": "系统参数已保存，新的借阅、续借、预约与罚款业务将立即按新参数执行。"}

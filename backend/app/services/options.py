"""商家级设置读写。缺失或非法时回落到默认值。

店名不在这张表里，统一存 merchants.name，避免两处不一致。
"""

from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deps import Actor
from app.errors import AppError, ForbiddenError, NotFoundError
from app.models import Merchant, MerchantSetting
from app.services.audit import write_audit
from app.timeutil import now_text

DEFAULTS = {
    "last_tea_cents": 200,
    "deposit_low_cents": 3000,
    "deposit_high_cents": 6000,
    "dividend_rate_percent": 50,
    "dividend_mode": "percent",
    "dividend_fixed_cents": 0,
    "player_portal_enabled": 0,
    "settle_mode_enabled": 0,
    "settle_stake_cents": 3000,
    "website_url": "",
}

# 新商家的默认配置。与 migrations.DEFAULT_SETTINGS 保持一致。
MERCHANT_DEFAULTS: tuple[tuple[str, str], ...] = (
    ("last_tea_cents", "200"),
    ("deposit_low_cents", "3000"),
    ("deposit_high_cents", "6000"),
    ("dividend_rate_percent", "50"),
    ("dividend_mode", "percent"),
    ("dividend_fixed_cents", "0"),
    ("player_portal_enabled", "0"),
    ("settle_mode_enabled", "0"),
    ("settle_stake_cents", "3000"),
    ("website_url", ""),
)

# 分红方式：percent=按茶水比例，fixed=每局固定金额
DIVIDEND_MODES = ("percent", "fixed")
# 每局固定分红上限 1 万元，防止误把「元」当「分」填
MAX_DIVIDEND_FIXED_CENTS = 1_000_000
MAX_SETTLE_STAKE_CENTS = 1_000_000


def _read_all(session: Session, merchant_id: int) -> dict[str, str]:
    rows = session.scalars(
        select(MerchantSetting).where(MerchantSetting.merchant_id == merchant_id)
    )
    return {row.key: row.value for row in rows}


def get_int(session: Session, merchant_id: int, key: str) -> int:
    raw = _read_all(session, merchant_id).get(key)
    try:
        return int(raw) if raw is not None else int(DEFAULTS[key])
    except (TypeError, ValueError, KeyError):
        return int(DEFAULTS.get(key, 0))


def get_merchant(session: Session, merchant_id: int) -> Merchant:
    merchant = session.get(Merchant, merchant_id)
    if merchant is None:
        raise NotFoundError("找不到这个商家")
    return merchant


def thresholds(session: Session, merchant_id: int) -> tuple[int, int]:
    low = get_int(session, merchant_id, "deposit_low_cents")
    high = get_int(session, merchant_id, "deposit_high_cents")
    if high <= low:
        return int(DEFAULTS["deposit_low_cents"]), int(DEFAULTS["deposit_high_cents"])
    return low, high


def last_tea_cents(session: Session, merchant_id: int) -> int:
    value = get_int(session, merchant_id, "last_tea_cents")
    return value if value >= 0 else int(DEFAULTS["last_tea_cents"])


def dividend_rate(session: Session, merchant_id: int) -> int:
    value = get_int(session, merchant_id, "dividend_rate_percent")
    return min(100, max(0, value))


def get_text(session: Session, merchant_id: int, key: str) -> str:
    raw = _read_all(session, merchant_id).get(key)
    if raw is None:
        return str(DEFAULTS.get(key, ""))
    return raw


def dividend_mode(session: Session, merchant_id: int) -> str:
    value = get_text(session, merchant_id, "dividend_mode").strip()
    return value if value in DIVIDEND_MODES else "percent"


def dividend_fixed_cents(session: Session, merchant_id: int) -> int:
    value = get_int(session, merchant_id, "dividend_fixed_cents")
    return max(0, min(MAX_DIVIDEND_FIXED_CENTS, value))


def player_portal_enabled(session: Session, merchant_id: int) -> bool:
    return get_int(session, merchant_id, "player_portal_enabled") == 1


def settle_mode_enabled(session: Session, merchant_id: int) -> bool:
    return get_int(session, merchant_id, "settle_mode_enabled") == 1


def settle_stake_cents(session: Session, merchant_id: int) -> int:
    value = get_int(session, merchant_id, "settle_stake_cents")
    if value < 100 or value > MAX_SETTLE_STAKE_CENTS:
        return int(DEFAULTS["settle_stake_cents"])
    return value


def _validate_website_url(raw: str) -> str:
    url = (raw or "").strip()
    if not url:
        return ""
    if any(ch in url for ch in "\r\n\t "):
        raise AppError("官网地址不能包含空格或换行")
    if len(url) > 200:
        raise AppError("官网地址不能超过 200 个字符")
    parsed = urlsplit(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise AppError("官网地址需以 http:// 或 https:// 开头")
    return url


def website_url(session: Session, merchant_id: int) -> str:
    raw = get_text(session, merchant_id, "website_url").strip()
    if not raw:
        return ""
    parsed = urlsplit(raw)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return ""
    return raw


def snapshot(session: Session, merchant_id: int, *, include_dividend: bool = True) -> dict:
    merchant = get_merchant(session, merchant_id)
    low, high = thresholds(session, merchant_id)
    data = {
        "last_tea_cents": last_tea_cents(session, merchant_id),
        "deposit_low_cents": low,
        "deposit_high_cents": high,
        "shop_name": merchant.name,
        "player_portal_enabled": player_portal_enabled(session, merchant_id),
        "settle_mode_enabled": settle_mode_enabled(session, merchant_id),
        "settle_stake_cents": settle_stake_cents(session, merchant_id),
        "website_url": website_url(session, merchant_id),
    }
    if include_dividend:
        data["dividend_rate_percent"] = dividend_rate(session, merchant_id)
        data["dividend_mode"] = dividend_mode(session, merchant_id)
        data["dividend_fixed_cents"] = dividend_fixed_cents(session, merchant_id)
    return data


def set_text(
    session: Session,
    merchant_id: int,
    key: str,
    value: str,
    actor_id: int | None = None,
) -> None:
    stamp = now_text()
    row = session.get(MerchantSetting, (merchant_id, key))
    if row is None:
        session.add(
            MerchantSetting(
                merchant_id=merchant_id,
                key=key,
                value=value,
                updated_at=stamp,
                updated_by=actor_id,
            )
        )
    else:
        row.value = value
        row.updated_at = stamp
        row.updated_by = actor_id


def seed_defaults(
    session: Session, merchant_id: int, actor_id: int | None = None
) -> None:
    """新商家建好后的默认配置；已存在的键不覆盖。"""
    for key, value in MERCHANT_DEFAULTS:
        if session.get(MerchantSetting, (merchant_id, key)) is None:
            set_text(session, merchant_id, key, value, actor_id)


def set_int(
    session: Session,
    merchant_id: int,
    key: str,
    value: int,
    actor_id: int | None = None,
) -> None:
    """内部用：开局后记住本次茶水，不校验管理员。"""
    stamp = now_text()
    row = session.get(MerchantSetting, (merchant_id, key))
    if row is None:
        session.add(
            MerchantSetting(
                merchant_id=merchant_id,
                key=key,
                value=str(int(value)),
                updated_at=stamp,
                updated_by=actor_id,
            )
        )
    else:
        row.value = str(int(value))
        row.updated_at = stamp
        row.updated_by = actor_id


def update(
    session: Session,
    actor: Actor,
    *,
    last_tea_cents: int | None = None,
    deposit_low_cents: int | None = None,
    deposit_high_cents: int | None = None,
    dividend_rate_percent: int | None = None,
    dividend_mode: str | None = None,
    dividend_fixed_cents: int | None = None,
    shop_name: str | None = None,
    player_portal_enabled: bool | None = None,
    settle_mode_enabled: bool | None = None,
    settle_stake_cents: int | None = None,
    website_url: str | None = None,
    ip: str = "",
) -> dict:
    if not actor.is_admin:
        raise ForbiddenError("只有管理员可以改设置")

    merchant_id = actor.merchant_id
    merchant = get_merchant(session, merchant_id)

    updates: dict[str, str] = {}
    if last_tea_cents is not None:
        if last_tea_cents < 0:
            raise AppError("茶水不能为负")
        updates["last_tea_cents"] = str(int(last_tea_cents))
    if deposit_low_cents is not None:
        if deposit_low_cents < 0:
            raise AppError("押金阈值不能为负")
        updates["deposit_low_cents"] = str(int(deposit_low_cents))
    if deposit_high_cents is not None:
        if deposit_high_cents < 0:
            raise AppError("押金阈值不能为负")
        updates["deposit_high_cents"] = str(int(deposit_high_cents))
    if dividend_rate_percent is not None:
        if dividend_rate_percent < 0 or dividend_rate_percent > 100:
            raise AppError("分红比例要在 0~100 之间")
        updates["dividend_rate_percent"] = str(int(dividend_rate_percent))
    if dividend_mode is not None:
        if dividend_mode not in DIVIDEND_MODES:
            raise AppError("分红方式只能选按比例或按局固定")
        updates["dividend_mode"] = dividend_mode
    if dividend_fixed_cents is not None:
        if dividend_fixed_cents < 0:
            raise AppError("每局固定分红不能为负")
        if dividend_fixed_cents > MAX_DIVIDEND_FIXED_CENTS:
            raise AppError("每局固定分红不能超过 10000 元")
        updates["dividend_fixed_cents"] = str(int(dividend_fixed_cents))
    if player_portal_enabled is not None:
        updates["player_portal_enabled"] = "1" if player_portal_enabled else "0"
    if settle_mode_enabled is not None:
        updates["settle_mode_enabled"] = "1" if settle_mode_enabled else "0"
    if settle_stake_cents is not None:
        if settle_stake_cents < 100 or settle_stake_cents > MAX_SETTLE_STAKE_CENTS:
            raise AppError("单局输赢基数需在 1 ~ 10000 元之间")
        updates["settle_stake_cents"] = str(int(settle_stake_cents))
    if website_url is not None:
        updates["website_url"] = _validate_website_url(website_url)

    if "deposit_low_cents" in updates or "deposit_high_cents" in updates:
        current = snapshot(session, merchant_id)
        low = updates.get("deposit_low_cents", str(current["deposit_low_cents"]))
        high = updates.get("deposit_high_cents", str(current["deposit_high_cents"]))
        if int(high) <= int(low):
            raise AppError("押金上限必须大于下限")

    if "dividend_mode" in updates or "dividend_fixed_cents" in updates:
        current = snapshot(session, merchant_id)
        mode = updates.get("dividend_mode", current["dividend_mode"])
        fixed = int(updates.get("dividend_fixed_cents", current["dividend_fixed_cents"]))
        if mode == "fixed" and fixed <= 0:
            raise AppError("按局分红时，每局固定金额要大于 0")

    stamp = now_text()
    existing = {
        row.key: row
        for row in session.scalars(
            select(MerchantSetting).where(MerchantSetting.merchant_id == merchant_id)
        )
    }
    for key, value in updates.items():
        row = existing.get(key)
        if row is None:
            session.add(
                MerchantSetting(
                    merchant_id=merchant_id,
                    key=key,
                    value=value,
                    updated_at=stamp,
                    updated_by=actor.id,
                )
            )
        else:
            row.value = value
            row.updated_at = stamp
            row.updated_by = actor.id

    renamed = False
    if shop_name is not None:
        name = shop_name.strip()[:64]
        if not name:
            raise AppError("店名不能为空")
        clash = session.scalar(
            select(Merchant.id).where(
                Merchant.name == name, Merchant.id != merchant_id
            )
        )
        if clash is not None:
            raise AppError("店名已被占用")
        if name != merchant.name:
            merchant.name = name
            merchant.updated_at = stamp
            renamed = True

    if updates or renamed:
        detail = "修改 " + "、".join(list(updates) + (["shop_name"] if renamed else []))
        write_audit(
            session,
            merchant_id=merchant_id,
            user_id=actor.id,
            action="update_settings",
            target_type="settings",
            detail=detail,
            ip=ip,
        )
    return snapshot(session, merchant_id)


_TOOL_ID_RE = re.compile(r"^[a-z0-9_-]{1,32}$")


def _tools_order_key(user_id: int) -> str:
    return f"tools_order_u{int(user_id)}"


def get_tools_order(session: Session, merchant_id: int, user_id: int) -> list[str]:
    raw = get_text(session, merchant_id, _tools_order_key(user_id)).strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except ValueError:
        return []
    if not isinstance(parsed, list):
        return []
    seen: set[str] = set()
    out: list[str] = []
    for item in parsed:
        if isinstance(item, str) and _TOOL_ID_RE.match(item) and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def set_tools_order(
    session: Session, actor: Actor, order: list[str]
) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in order or []:
        tid = str(item or "").strip()
        if not tid:
            continue
        if not _TOOL_ID_RE.match(tid):
            raise AppError(f"非法小工具标识：{tid}")
        if tid not in seen:
            seen.add(tid)
            cleaned.append(tid)
    set_text(
        session,
        actor.merchant_id,
        _tools_order_key(actor.id),
        json.dumps(cleaned, ensure_ascii=False),
        actor.id,
    )
    session.flush()
    return cleaned

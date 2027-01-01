"""频道收支：期初结余、发工资自动入账、手动收支记账、作废留痕与凭证图片管理。"""

from __future__ import annotations

from datetime import date
import json
import logging
from pathlib import Path
from uuid import uuid4

from sqlalchemy import case, desc, func, or_, select
from sqlalchemy.orm import Session

from app import db as dbmod
from app.deps import Actor
from app.errors import AppError, ForbiddenError, NotFoundError
from app.models import (
    ChannelFinanceConfig,
    ChannelFinanceEntry,
    ChannelFinanceVoucher,
    SalaryPayment,
    User,
)
from app.serializers import user_brief
from app.services.audit import write_audit
from app.services.players import clean_text
from app.timeutil import now_cn, now_text

logger = logging.getLogger(__name__)

MAX_VOUCHERS_PER_ENTRY = 5
MAX_VOUCHER_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_EXPENSE_PRESETS = 30
OTHER_EXPENSE_LABEL = "其他"
DEFAULT_EXPENSE_PRESETS: tuple[dict, ...] = (
    {"label": "7连败", "default_amount_cents": None},
    {"label": "辅助三胜", "default_amount_cents": None},
    {"label": "五杀", "default_amount_cents": None},
)
DEFAULT_EXPENSE_PRESET_LABEL = "7连败"
VALID_KINDS = ("income", "expense")
VALID_STATUSES = ("all", "live", "voided")


def voucher_root() -> Path:
    """凭证文件保存目录（与数据库同目录的 channel_vouchers，不随代码发布被覆盖）。"""
    return dbmod.current_path().resolve().parent / "channel_vouchers"


def _detect_image_type(data: bytes) -> tuple[str, str]:
    """用文件头魔数校验真实图片格式，防止伪造后缀或脚本文件落地。"""
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg", "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png", "image/png"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ".gif", "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp", "image/webp"
    raise AppError("仅支持 JPG、PNG、WEBP、GIF 格式的图片")


def _parse_day(raw: str | None, *, default_today: bool = True) -> str:
    text = (raw or "").strip()
    if not text:
        if default_today:
            return now_cn().strftime("%Y-%m-%d")
        return ""
    if len(text) != 10:
        raise AppError("日期格式不正确，应为 YYYY-MM-DD")
    try:
        date.fromisoformat(text)
    except ValueError as exc:
        raise AppError("日期格式不正确，应为 YYYY-MM-DD") from exc
    return text


def _format_yuan(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    abs_cents = abs(int(cents))
    return f"{sign}{abs_cents / 100:.2f}"


def _salary_reason_text(
    wage_date: str, tea_cents: int, dividend_cents: int
) -> str:
    try:
        day = date.fromisoformat(wage_date[:10])
        day_label = f"{day.month}月{day.day}日"
    except ValueError:
        day_label = wage_date
    return (
        f"{day_label}频道收入（茶水 ¥{_format_yuan(tea_cents)}"
        f" − 工资 ¥{_format_yuan(dividend_cents)}）"
    )


def _get_entry_or_404(
    session: Session, merchant_id: int, entry_id: int
) -> ChannelFinanceEntry:
    entry = session.get(ChannelFinanceEntry, int(entry_id))
    if entry is None or int(entry.merchant_id) != merchant_id:
        raise NotFoundError("找不到该收支记录")
    return entry


def _default_presets_payload() -> tuple[list[dict], str]:
    return [dict(item) for item in DEFAULT_EXPENSE_PRESETS], DEFAULT_EXPENSE_PRESET_LABEL


def _load_presets(raw_json: str | None) -> tuple[list[dict], str]:
    text = (raw_json or "").strip()
    if not text:
        return _default_presets_payload()
    try:
        parsed = json.loads(text)
    except ValueError:
        return _default_presets_payload()
    if not isinstance(parsed, dict) or not isinstance(parsed.get("items"), list):
        return _default_presets_payload()

    items: list[dict] = []
    seen: set[str] = set()
    for raw in parsed["items"]:
        if not isinstance(raw, dict):
            continue
        label = str(raw.get("label") or "").strip()[:40]
        if not label or label == OTHER_EXPENSE_LABEL or label in seen:
            continue
        seen.add(label)
        amt = raw.get("default_amount_cents")
        clean_amt = int(amt) if isinstance(amt, int) and amt > 0 else None
        items.append({"label": label, "default_amount_cents": clean_amt})

    default_label = str(parsed.get("default_label") or "").strip()[:40]
    if default_label != OTHER_EXPENSE_LABEL and default_label not in seen:
        default_label = items[0]["label"] if items else OTHER_EXPENSE_LABEL
    return items, default_label


def _normalize_presets(
    items: list[dict], default_label: str | None
) -> tuple[list[dict], str]:
    if len(items) > MAX_EXPENSE_PRESETS:
        raise AppError(f"支出原因预设最多配置 {MAX_EXPENSE_PRESETS} 项")
    clean_items: list[dict] = []
    seen: set[str] = set()
    for raw in items:
        label = clean_text(str(raw.get("label") or ""), "预设原因名称", 40)
        if not label:
            raise AppError("预设原因名称不能为空")
        if label == OTHER_EXPENSE_LABEL:
            raise AppError("「其他」为系统固定兜底选项，无需重复添加")
        if label in seen:
            raise AppError(f"预设原因名称不能重复：{label}")
        seen.add(label)
        amt = raw.get("default_amount_cents")
        if amt is None:
            clean_amt = None
        else:
            clean_amt = int(amt)
            if clean_amt <= 0 or clean_amt > 100_000_000:
                raise AppError(f"「{label}」的默认金额需大于 0")
        clean_items.append({"label": label, "default_amount_cents": clean_amt})

    clean_default = clean_text(default_label or "", "默认原因", 40)
    if clean_default != OTHER_EXPENSE_LABEL and clean_default not in seen:
        clean_default = (
            clean_items[0]["label"] if clean_items else OTHER_EXPENSE_LABEL
        )
    return clean_items, clean_default


def _serialize_config(session: Session, config: ChannelFinanceConfig | None) -> dict:
    if config is None:
        presets, default_preset = _default_presets_payload()
        return {
            "opening_balance_cents": 0,
            "opening_note": "",
            "expense_presets": presets,
            "default_expense_preset": default_preset,
            "updated_by": None,
            "updated_at": None,
        }
    updater = session.get(User, config.updated_by) if config.updated_by else None
    presets, default_preset = _load_presets(config.expense_presets)
    return {
        "opening_balance_cents": int(config.opening_balance_cents),
        "opening_note": config.opening_note or "",
        "expense_presets": presets,
        "default_expense_preset": default_preset,
        "updated_by": user_brief(updater),
        "updated_at": config.updated_at,
    }


def _voucher_row(voucher: ChannelFinanceVoucher) -> dict:
    return {
        "id": int(voucher.id),
        "entry_id": int(voucher.entry_id),
        "file_name": voucher.file_name,
        "mime_type": voucher.mime_type,
        "size_bytes": int(voucher.size_bytes),
        "created_at": voucher.created_at,
    }


def _salary_restore_sets(
    session: Session, merchant_id: int, wage_dates: set[str]
) -> tuple[set[str], set[str]]:
    """查询指定工资日集合中：哪些仍有有效发薪记录、哪些已有有效发薪自动频道收入。"""
    if not wage_dates:
        return set(), set()
    live_salary_dates = set(
        session.scalars(
            select(SalaryPayment.wage_date)
            .where(
                SalaryPayment.merchant_id == merchant_id,
                SalaryPayment.wage_date.in_(wage_dates),
                SalaryPayment.voided_at.is_(None),
            )
            .distinct()
        )
    )
    live_cf_dates = set(
        session.scalars(
            select(ChannelFinanceEntry.salary_wage_date)
            .where(
                ChannelFinanceEntry.merchant_id == merchant_id,
                ChannelFinanceEntry.source == "salary",
                ChannelFinanceEntry.salary_wage_date.in_(wage_dates),
                ChannelFinanceEntry.voided_at.is_(None),
            )
            .distinct()
        )
    )
    return live_salary_dates, {d for d in live_cf_dates if d}


def _entry_row(
    entry: ChannelFinanceEntry,
    *,
    users: dict[int, User],
    vouchers: list[ChannelFinanceVoucher],
    can_pay_salary: bool = False,
    live_salary_wage_dates: set[str] | None = None,
    live_cf_salary_dates: set[str] | None = None,
) -> dict:
    recorder = users.get(int(entry.recorder_id))
    voider = users.get(int(entry.voided_by)) if entry.voided_by else None
    is_voided = entry.voided_at is not None
    is_manual = entry.source == "manual"
    is_salary = entry.source == "salary"
    wage_date = entry.salary_wage_date or ""
    can_restore = (
        is_salary
        and is_voided
        and can_pay_salary
        and bool(wage_date)
        and wage_date in (live_salary_wage_dates or set())
        and wage_date not in (live_cf_salary_dates or set())
    )
    return {
        "id": int(entry.id),
        "kind": entry.kind,
        "source": entry.source,
        "amount_cents": int(entry.amount_cents),
        "occurred_on": entry.occurred_on,
        "reason": entry.reason or "",
        "handler_name": entry.handler_name or "",
        "recorder": user_brief(recorder),
        "salary_wage_date": entry.salary_wage_date,
        "salary_period_start": entry.salary_period_start or "",
        "salary_period_end": entry.salary_period_end or "",
        "salary_tea_cents": int(entry.salary_tea_cents or 0),
        "salary_dividend_cents": int(entry.salary_dividend_cents or 0),
        "created_at": entry.created_at,
        "updated_at": entry.updated_at,
        "voided": is_voided,
        "voided_at": entry.voided_at,
        "voided_by": user_brief(voider),
        "void_note": entry.void_note or "",
        "editable": is_manual and not is_voided,
        "voidable": (not is_voided) and (is_manual or (is_salary and can_pay_salary)),
        "restorable": can_restore,
        "vouchers": [_voucher_row(v) for v in vouchers],
    }


def _serialize_single_entry(
    session: Session, entry: ChannelFinanceEntry, *, can_pay_salary: bool = False
) -> dict:
    user_ids = {int(entry.recorder_id)}
    if entry.voided_by:
        user_ids.add(int(entry.voided_by))
    users = {
        int(u.id): u
        for u in session.scalars(select(User).where(User.id.in_(user_ids)))
    }
    vouchers = list(
        session.scalars(
            select(ChannelFinanceVoucher)
            .where(ChannelFinanceVoucher.entry_id == entry.id)
            .order_by(ChannelFinanceVoucher.id.asc())
        )
    )
    live_salary_dates: set[str] = set()
    live_cf_dates: set[str] = set()
    if (
        can_pay_salary
        and entry.source == "salary"
        and entry.voided_at is not None
        and entry.salary_wage_date
    ):
        live_salary_dates, live_cf_dates = _salary_restore_sets(
            session, int(entry.merchant_id), {entry.salary_wage_date}
        )
    return _entry_row(
        entry,
        users=users,
        vouchers=vouchers,
        can_pay_salary=can_pay_salary,
        live_salary_wage_dates=live_salary_dates,
        live_cf_salary_dates=live_cf_dates,
    )


def get_config(session: Session, merchant_id: int) -> dict:
    config = session.get(ChannelFinanceConfig, merchant_id)
    return _serialize_config(session, config)


def update_config(
    session: Session,
    actor: Actor,
    *,
    opening_balance_cents: int | None = None,
    opening_note: str | None = None,
    expense_presets: list[dict] | None = None,
    default_expense_preset: str | None = None,
    update_presets: bool = False,
    update_default_preset: bool = False,
    ip: str = "",
) -> dict:
    merchant_id = actor.merchant_id
    stamp = now_text()
    config = session.get(ChannelFinanceConfig, merchant_id)
    if config is None:
        default_items, default_label = _default_presets_payload()
        config = ChannelFinanceConfig(
            merchant_id=merchant_id,
            opening_balance_cents=0,
            opening_note="",
            expense_presets=json.dumps(
                {"items": default_items, "default_label": default_label},
                ensure_ascii=False,
            ),
            updated_by=actor.id,
            updated_at=stamp,
        )
        session.add(config)

    changes: list[str] = []
    if opening_balance_cents is not None:
        config.opening_balance_cents = int(opening_balance_cents)
        changes.append(f"期初结余 ¥{_format_yuan(int(opening_balance_cents))}")
    if opening_note is not None:
        clean_note = clean_text(opening_note, "备注", 200)
        config.opening_note = clean_note
        if clean_note:
            changes.append(f"备注（{clean_note}）")

    if update_presets or update_default_preset:
        cur_items, cur_default = _load_presets(config.expense_presets)
        next_items_raw = expense_presets if update_presets and expense_presets is not None else cur_items
        next_default_raw = (
            default_expense_preset if update_default_preset else cur_default
        )
        clean_items, clean_default = _normalize_presets(
            next_items_raw, next_default_raw
        )
        config.expense_presets = json.dumps(
            {"items": clean_items, "default_label": clean_default},
            ensure_ascii=False,
        )
        changes.append(f"支出预设 {len(clean_items)} 项（默认：{clean_default}）")

    config.updated_by = actor.id
    config.updated_at = stamp
    session.flush()
    write_audit(
        session,
        merchant_id=merchant_id,
        user_id=actor.id,
        action="update_channel_opening_balance",
        target_type="channel_finance_config",
        target_id=merchant_id,
        detail="更新频道收支设置：" + ("；".join(changes) if changes else "无变更"),
        ip=ip,
    )
    return _serialize_config(session, config)


def _running_balances_for_merchant(
    session: Session,
    merchant_id: int,
    opening_cents: int,
    target_ids: set[int],
) -> dict[int, tuple[int, int]]:
    """按 (occurred_on ASC, id ASC) 从期初结余动态回放全部有效记录，返回 target_ids 的 (变前, 变后) 余额（分）。

    不落库快照，避免补录历史日期、改日期、调期初或作废/恢复后出现历史余额错位。
    """
    if not target_ids:
        return {}
    rows = session.execute(
        select(
            ChannelFinanceEntry.id,
            ChannelFinanceEntry.kind,
            ChannelFinanceEntry.amount_cents,
        )
        .where(
            ChannelFinanceEntry.merchant_id == merchant_id,
            ChannelFinanceEntry.voided_at.is_(None),
        )
        .order_by(
            ChannelFinanceEntry.occurred_on.asc(),
            ChannelFinanceEntry.id.asc(),
        )
    ).all()
    bal = int(opening_cents)
    result: dict[int, tuple[int, int]] = {}
    for eid, kind, amount_cents in rows:
        raw_id = int(eid)
        amt = int(amount_cents or 0)
        before = bal
        after = bal + amt if kind == "income" else bal - amt
        if raw_id in target_ids:
            result[raw_id] = (before, after)
        bal = after
    return result


def list_entries(
    session: Session,
    merchant_id: int,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    kind: str = "all",
    status: str = "all",
    q: str = "",
    page: int = 1,
    page_size: int = 50,
    can_pay_salary: bool = False,
) -> dict:
    from_day = _parse_day(date_from, default_today=False)
    to_day = _parse_day(date_to, default_today=False)
    if from_day and to_day and from_day > to_day:
        raise AppError("开始日期不能晚于结束日期")

    clean_kind = kind if kind in ("all", *VALID_KINDS) else "all"
    clean_status = status if status in VALID_STATUSES else "all"
    keyword = (q or "").strip()

    config_data = get_config(session, merchant_id)
    opening_cents = int(config_data["opening_balance_cents"])

    # 1) 全历史总余额（不受当前筛选条件影响，只看未作废记录）
    balance_row = session.execute(
        select(
            func.coalesce(
                func.sum(
                    case(
                        (
                            (ChannelFinanceEntry.kind == "income")
                            & ChannelFinanceEntry.voided_at.is_(None),
                            ChannelFinanceEntry.amount_cents,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (ChannelFinanceEntry.kind == "expense")
                            & ChannelFinanceEntry.voided_at.is_(None),
                            ChannelFinanceEntry.amount_cents,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
        ).where(ChannelFinanceEntry.merchant_id == merchant_id)
    ).one()
    all_income_cents = int(balance_row[0] or 0)
    all_expense_cents = int(balance_row[1] or 0)
    balance = {
        "opening_balance_cents": opening_cents,
        "all_income_cents": all_income_cents,
        "all_expense_cents": all_expense_cents,
        "current_balance_cents": opening_cents + all_income_cents - all_expense_cents,
    }

    # 2) 区间/关键词/类型筛选条件（先不含 status，用于汇总区间有效收支与状态计数）
    base_conds = [ChannelFinanceEntry.merchant_id == merchant_id]
    if from_day:
        base_conds.append(ChannelFinanceEntry.occurred_on >= from_day)
    if to_day:
        base_conds.append(ChannelFinanceEntry.occurred_on <= to_day)
    if clean_kind != "all":
        base_conds.append(ChannelFinanceEntry.kind == clean_kind)
    if keyword:
        matched_user_ids = list(
            session.scalars(
                select(User.id).where(
                    User.merchant_id == merchant_id,
                    or_(
                        User.display_name.contains(keyword),
                        User.username.contains(keyword),
                    ),
                )
            )
        )
        kw_clauses = [
            ChannelFinanceEntry.reason.contains(keyword),
            ChannelFinanceEntry.handler_name.contains(keyword),
            ChannelFinanceEntry.void_note.contains(keyword),
        ]
        if matched_user_ids:
            kw_clauses.append(ChannelFinanceEntry.recorder_id.in_(matched_user_ids))
        base_conds.append(or_(*kw_clauses))

    period_row = session.execute(
        select(
            func.coalesce(
                func.sum(
                    case(
                        (
                            (ChannelFinanceEntry.kind == "income")
                            & ChannelFinanceEntry.voided_at.is_(None),
                            ChannelFinanceEntry.amount_cents,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            (ChannelFinanceEntry.kind == "expense")
                            & ChannelFinanceEntry.voided_at.is_(None),
                            ChannelFinanceEntry.amount_cents,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (ChannelFinanceEntry.voided_at.is_(None), 1),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (ChannelFinanceEntry.voided_at.is_not(None), 1),
                        else_=0,
                    )
                ),
                0,
            ),
        ).where(*base_conds)
    ).one()
    period_income = int(period_row[0] or 0)
    period_expense = int(period_row[1] or 0)
    period_summary = {
        "income_cents": period_income,
        "expense_cents": period_expense,
        "net_cents": period_income - period_expense,
        "live_count": int(period_row[2] or 0),
        "voided_count": int(period_row[3] or 0),
    }

    # 3) 列表分页查询
    list_conds = list(base_conds)
    if clean_status == "live":
        list_conds.append(ChannelFinanceEntry.voided_at.is_(None))
    elif clean_status == "voided":
        list_conds.append(ChannelFinanceEntry.voided_at.is_not(None))

    total = int(
        session.scalar(
            select(func.count()).select_from(ChannelFinanceEntry).where(*list_conds)
        )
        or 0
    )
    if total == 0:
        return {
            "config": config_data,
            "balance": balance,
            "period_summary": period_summary,
            "items": [],
            "total": 0,
            "page": page,
            "page_size": page_size,
        }

    offset = (page - 1) * page_size
    rows = list(
        session.scalars(
            select(ChannelFinanceEntry)
            .where(*list_conds)
            .order_by(
                desc(ChannelFinanceEntry.occurred_on),
                desc(ChannelFinanceEntry.id),
            )
            .offset(offset)
            .limit(page_size)
        )
    )

    user_ids: set[int] = set()
    entry_ids: list[int] = []
    for row in rows:
        entry_ids.append(int(row.id))
        user_ids.add(int(row.recorder_id))
        if row.voided_by:
            user_ids.add(int(row.voided_by))

    users = (
        {
            int(u.id): u
            for u in session.scalars(select(User).where(User.id.in_(user_ids)))
        }
        if user_ids
        else {}
    )
    vouchers_by_entry: dict[int, list[ChannelFinanceVoucher]] = {}
    if entry_ids:
        for v in session.scalars(
            select(ChannelFinanceVoucher)
            .where(
                ChannelFinanceVoucher.merchant_id == merchant_id,
                ChannelFinanceVoucher.entry_id.in_(entry_ids),
            )
            .order_by(ChannelFinanceVoucher.id.asc())
        ):
            vouchers_by_entry.setdefault(int(v.entry_id), []).append(v)

    voided_salary_dates: set[str] = set()
    if can_pay_salary:
        for row in rows:
            if (
                row.source == "salary"
                and row.voided_at is not None
                and row.salary_wage_date
            ):
                voided_salary_dates.add(row.salary_wage_date)
    live_salary_dates, live_cf_dates = _salary_restore_sets(
        session, merchant_id, voided_salary_dates
    )

    live_ids = {int(row.id) for row in rows if row.voided_at is None}
    running_balances = _running_balances_for_merchant(
        session, merchant_id, opening_cents, live_ids
    )

    items = []
    for row in rows:
        item = _entry_row(
            row,
            users=users,
            vouchers=vouchers_by_entry.get(int(row.id), []),
            can_pay_salary=can_pay_salary,
            live_salary_wage_dates=live_salary_dates,
            live_cf_salary_dates=live_cf_dates,
        )
        pair = running_balances.get(int(row.id))
        item["balance_before_cents"] = pair[0] if pair is not None else None
        item["balance_after_cents"] = pair[1] if pair is not None else None
        items.append(item)
    return {
        "config": config_data,
        "balance": balance,
        "period_summary": period_summary,
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def create_entry(
    session: Session,
    actor: Actor,
    *,
    kind: str,
    amount_cents: int,
    occurred_on: str | None = None,
    reason: str,
    handler_name: str = "",
    ip: str = "",
) -> dict:
    if kind not in VALID_KINDS:
        raise AppError("收支类型只能是 income 或 expense")
    if int(amount_cents) <= 0:
        raise AppError("金额必须大于 0")
    day = _parse_day(occurred_on, default_today=True)
    clean_reason = clean_text(reason, "原因", 300)
    if not clean_reason:
        raise AppError("请填写收支原因或说明")
    clean_handler = clean_text(handler_name, "经手人", 64)

    stamp = now_text()
    entry = ChannelFinanceEntry(
        merchant_id=actor.merchant_id,
        kind=kind,
        source="manual",
        amount_cents=int(amount_cents),
        occurred_on=day,
        reason=clean_reason,
        handler_name=clean_handler,
        recorder_id=actor.id,
        created_at=stamp,
        updated_at=stamp,
    )
    session.add(entry)
    session.flush()

    label = "支出" if kind == "expense" else "其他收入"
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="create_channel_finance_entry",
        target_type="channel_finance_entry",
        target_id=entry.id,
        detail=(
            f"登记频道{label} ¥{_format_yuan(int(amount_cents))}"
            f"（{day}）：{clean_reason}"
        ),
        ip=ip,
    )
    return _serialize_single_entry(session, entry)


def update_entry(
    session: Session,
    actor: Actor,
    entry_id: int,
    *,
    occurred_on: str | None = None,
    reason: str | None = None,
    handler_name: str | None = None,
    ip: str = "",
) -> dict:
    entry = _get_entry_or_404(session, actor.merchant_id, entry_id)
    if entry.source != "manual":
        raise AppError("发工资自动入账记录不可编辑")
    if entry.voided_at is not None:
        raise AppError("已作废记录不可编辑")

    changes: list[str] = []
    if occurred_on is not None:
        day = _parse_day(occurred_on, default_today=False)
        if not day:
            raise AppError("请填写发生日期")
        if day != entry.occurred_on:
            entry.occurred_on = day
            changes.append("日期")
    if reason is not None:
        clean_reason = clean_text(reason, "原因", 300)
        if not clean_reason:
            raise AppError("原因不能为空")
        if clean_reason != entry.reason:
            entry.reason = clean_reason
            changes.append("原因")
    if handler_name is not None:
        clean_handler = clean_text(handler_name, "经手人", 64)
        if clean_handler != entry.handler_name:
            entry.handler_name = clean_handler
            changes.append("经手人")

    if changes:
        entry.updated_at = now_text()
        session.flush()
        write_audit(
            session,
            merchant_id=actor.merchant_id,
            user_id=actor.id,
            action="update_channel_finance_entry",
            target_type="channel_finance_entry",
            target_id=entry.id,
            detail="修改频道收支记录：" + "、".join(changes),
            ip=ip,
        )
    return _serialize_single_entry(session, entry)


def void_entry(
    session: Session,
    actor: Actor,
    entry_id: int,
    *,
    note: str = "",
    ip: str = "",
) -> dict:
    entry = _get_entry_or_404(session, actor.merchant_id, entry_id)
    if entry.source == "salary" and not actor.can_pay_salary:
        raise ForbiddenError("仅开启发工资权限的管理员可作废发薪自动收入")
    if entry.voided_at is not None:
        raise AppError("该记录已作废，无需重复操作")

    clean_note = clean_text(note, "作废原因", 200)
    stamp = now_text()
    entry.voided_at = stamp
    entry.voided_by = actor.id
    entry.void_note = clean_note
    entry.updated_at = stamp
    session.flush()

    prefix = "作废发薪自动频道收入" if entry.source == "salary" else "作废频道收支"
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="void_channel_finance_entry",
        target_type="channel_finance_entry",
        target_id=entry.id,
        detail=(
            f"{prefix} #{entry.id} ¥{_format_yuan(int(entry.amount_cents))}"
            + (f"（{clean_note}）" if clean_note else "")
        ),
        ip=ip,
    )
    return _serialize_single_entry(
        session, entry, can_pay_salary=actor.can_pay_salary
    )


def restore_entry(
    session: Session,
    actor: Actor,
    entry_id: int,
    *,
    ip: str = "",
) -> dict:
    """恢复已作废的发薪自动频道收入（仅限具备发工资权限的管理员，且受双护栏保护）。"""
    entry = _get_entry_or_404(session, actor.merchant_id, entry_id)
    if entry.source != "salary":
        raise AppError("手动收支记录作废后不可恢复，如需调整请重新登记")
    if not actor.can_pay_salary:
        raise ForbiddenError("仅开启发工资权限的管理员可恢复发薪自动收入")
    if entry.voided_at is None:
        raise AppError("该记录当前有效，无需恢复")

    wage_date = entry.salary_wage_date or ""
    if not wage_date:
        raise AppError("该记录缺少关联工资日，无法恢复")

    has_live_salary = session.scalar(
        select(SalaryPayment.id).where(
            SalaryPayment.merchant_id == actor.merchant_id,
            SalaryPayment.wage_date == wage_date,
            SalaryPayment.voided_at.is_(None),
        )
    )
    if has_live_salary is None:
        raise AppError("该工资日的发工资记录已全部撤销，无法恢复对应频道收入")

    conflict = session.scalar(
        select(ChannelFinanceEntry.id).where(
            ChannelFinanceEntry.merchant_id == actor.merchant_id,
            ChannelFinanceEntry.source == "salary",
            ChannelFinanceEntry.salary_wage_date == wage_date,
            ChannelFinanceEntry.voided_at.is_(None),
            ChannelFinanceEntry.id != entry.id,
        )
    )
    if conflict is not None:
        raise AppError("该工资日已存在另一条有效的发薪自动收入，不能重复恢复")

    entry.voided_at = None
    entry.voided_by = None
    entry.void_note = ""
    entry.updated_at = now_text()
    session.flush()

    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="restore_channel_finance_entry",
        target_type="channel_finance_entry",
        target_id=entry.id,
        detail=(
            f"恢复发薪自动频道收入 #{entry.id} ¥{_format_yuan(int(entry.amount_cents))}"
            f"（工资日 {wage_date}）"
        ),
        ip=ip,
    )
    return _serialize_single_entry(
        session, entry, can_pay_salary=actor.can_pay_salary
    )


def add_voucher(
    session: Session,
    actor: Actor,
    entry_id: int,
    *,
    file_name: str,
    data: bytes,
) -> dict:
    entry = _get_entry_or_404(session, actor.merchant_id, entry_id)
    if entry.source != "manual":
        raise AppError("发工资自动入账记录不支持上传凭证")
    if entry.voided_at is not None:
        raise AppError("已作废记录不可上传凭证")

    count = int(
        session.scalar(
            select(func.count())
            .select_from(ChannelFinanceVoucher)
            .where(ChannelFinanceVoucher.entry_id == entry.id)
        )
        or 0
    )
    if count >= MAX_VOUCHERS_PER_ENTRY:
        raise AppError(f"每条记录最多上传 {MAX_VOUCHERS_PER_ENTRY} 张凭证图片")

    if not data:
        raise AppError("上传的图片为空")
    if len(data) > MAX_VOUCHER_BYTES:
        raise AppError("单张图片不能超过 5 MB")

    ext, mime_type = _detect_image_type(data)
    safe_name = Path((file_name or "").strip()).name or f"voucher{ext}"
    safe_name = safe_name[:120]

    rel_path = f"{actor.merchant_id}/{uuid4().hex}{ext}"
    root = voucher_root()
    target = (root / rel_path).resolve()
    if not target.is_relative_to(root.resolve()):  # pragma: no cover - 防御性检查
        raise AppError("文件路径无效")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)

    try:
        voucher = ChannelFinanceVoucher(
            entry_id=entry.id,
            merchant_id=actor.merchant_id,
            file_name=safe_name,
            stored_path=rel_path,
            mime_type=mime_type,
            size_bytes=len(data),
            created_at=now_text(),
        )
        session.add(voucher)
        entry.updated_at = now_text()
        session.flush()
    except Exception:
        target.unlink(missing_ok=True)
        raise

    return _voucher_row(voucher)


def delete_voucher(session: Session, actor: Actor, voucher_id: int) -> None:
    voucher = session.get(ChannelFinanceVoucher, int(voucher_id))
    if voucher is None or int(voucher.merchant_id) != actor.merchant_id:
        raise NotFoundError("找不到该凭证图片")

    entry = _get_entry_or_404(session, actor.merchant_id, int(voucher.entry_id))
    if entry.source != "manual":
        raise AppError("发工资自动入账记录不可删除凭证")
    if entry.voided_at is not None:
        raise AppError("已作废记录不可删除凭证")

    root = voucher_root().resolve()
    target = (root / voucher.stored_path).resolve()
    session.delete(voucher)
    entry.updated_at = now_text()
    session.flush()
    if target.is_relative_to(root) and target.exists():
        try:
            target.unlink()
        except OSError as exc:  # pragma: no cover
            logger.warning("删除凭证文件失败 %s: %s", target, exc)


def get_voucher_file(
    session: Session, merchant_id: int, voucher_id: int
) -> tuple[Path, str, str]:
    voucher = session.get(ChannelFinanceVoucher, int(voucher_id))
    if voucher is None or int(voucher.merchant_id) != merchant_id:
        raise NotFoundError("找不到该凭证图片")

    root = voucher_root().resolve()
    target = (root / voucher.stored_path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise NotFoundError("凭证图片文件不存在")
    return target, voucher.mime_type, voucher.file_name


def sync_from_salary_pay(
    session: Session,
    actor: Actor,
    *,
    wage_date: str,
    period_start: str,
    period_end: str,
    tea_cents: int,
    dividend_cents: int,
) -> ChannelFinanceEntry:
    """发工资时同步写入/更新该工资日的频道收入（按工资日去重，避免分批补发重复记账）。"""
    channel_cents = int(tea_cents) - int(dividend_cents)
    reason = _salary_reason_text(wage_date, int(tea_cents), int(dividend_cents))
    stamp = now_text()

    existing = session.scalar(
        select(ChannelFinanceEntry).where(
            ChannelFinanceEntry.merchant_id == actor.merchant_id,
            ChannelFinanceEntry.source == "salary",
            ChannelFinanceEntry.salary_wage_date == wage_date,
            ChannelFinanceEntry.voided_at.is_(None),
        )
    )
    if existing is not None:
        existing.amount_cents = channel_cents
        existing.occurred_on = wage_date
        existing.reason = reason
        existing.recorder_id = actor.id
        existing.salary_period_start = period_start
        existing.salary_period_end = period_end
        existing.salary_tea_cents = int(tea_cents)
        existing.salary_dividend_cents = int(dividend_cents)
        existing.updated_at = stamp
        session.flush()
        return existing

    entry = ChannelFinanceEntry(
        merchant_id=actor.merchant_id,
        kind="income",
        source="salary",
        amount_cents=channel_cents,
        occurred_on=wage_date,
        reason=reason,
        handler_name="",
        recorder_id=actor.id,
        salary_wage_date=wage_date,
        salary_period_start=period_start,
        salary_period_end=period_end,
        salary_tea_cents=int(tea_cents),
        salary_dividend_cents=int(dividend_cents),
        created_at=stamp,
        updated_at=stamp,
    )
    session.add(entry)
    session.flush()
    return entry


def void_from_salary(
    session: Session,
    actor: Actor,
    *,
    wage_date: str,
    note: str = "",
) -> bool:
    """当某个工资日下全部有效工资记录均已撤销时，同步作废对应的频道收入。"""
    entry = session.scalar(
        select(ChannelFinanceEntry).where(
            ChannelFinanceEntry.merchant_id == actor.merchant_id,
            ChannelFinanceEntry.source == "salary",
            ChannelFinanceEntry.salary_wage_date == wage_date,
            ChannelFinanceEntry.voided_at.is_(None),
        )
    )
    if entry is None:
        return False

    stamp = now_text()
    clean_note = clean_text(note, "备注", 160)
    entry.voided_at = stamp
    entry.voided_by = actor.id
    entry.void_note = f"发工资已撤销：{clean_note}" if clean_note else "发工资已撤销"
    entry.updated_at = stamp
    session.flush()
    return True

"""操作人汇总：取消班次后，按日期区间直接统计每位店员的经营动作。

- 场次：按 `played_at` 归属（补录昨天的局算昨天的）
- 押金：按 `created_at` 归属（钱是什么时候收/退的）
- 差额 = 加押金 - 退押金；正数是店员应交给店长的现金，负数是店长应补给店员
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import and_, case, exists, func, literal, not_, select
from sqlalchemy.orm import Session

from app.errors import AppError
from app.models import (
    CheckinReward,
    GameSession,
    LedgerEntry,
    LotteryDraw,
    Player,
    SalaryPayment,
    SessionPlayer,
    User,
)
from app.serializers import user_brief
from app.services import options
from app.services.dividend_math import dividend_by_mode, effective_dividend_rate
from app.timeutil import CN_TZ, moment_bounds, now_cn, parse_moment, parse_text

CASH_REASONS = ("add_deposit", "refund")
MAX_DAYS = 366


def parse_bounds(date_from: str | None, date_to: str | None) -> tuple[str, str]:
    """把区间参数规整成左右闭合的 ISO 文本，支持精确到分钟。"""
    try:
        start_text, end_text = moment_bounds(date_from, date_to)
        start = parse_moment(start_text)
        end = parse_moment(end_text)
    except ValueError as exc:
        raise AppError("时间格式不正确，应为 YYYY-MM-DD 或 YYYY-MM-DD HH:MM") from exc
    if (end - start).days > MAX_DAYS:
        raise AppError("一次最多统计一年")
    return start_text, end_text


def operator_summary(
    session: Session,
    merchant_id: int,
    date_from: str | None = None,
    date_to: str | None = None,
    *,
    use_summary_operator: bool = True,
    only_user_id: int | None = None,
    include_rate_meta: bool = True,
    exclude_hidden: bool = False,
) -> dict:
    start_text, end_text = parse_bounds(date_from, date_to)

    mode = options.dividend_mode(session, merchant_id)
    rate = options.dividend_rate(session, merchant_id)
    fixed = options.dividend_fixed_cents(session, merchant_id)

    buckets: dict[int, dict] = {}

    def bucket(user_id: int) -> dict:
        return buckets.setdefault(
            int(user_id),
            {
                "session_count": 0,
                "player_times": 0,
                "tea_cents": 0,
                "add_deposit_cents": 0,
                "refund_cents": 0,
            },
        )

    sp_tea = (
        select(
            SessionPlayer.session_id.label("session_id"),
            func.coalesce(func.sum(SessionPlayer.tea_fee_cents), 0).label("tea_total"),
        )
        .group_by(SessionPlayer.session_id)
        .subquery()
    )
    game_rows = session.execute(
        select(
            GameSession.operator_id,
            func.count(),
            func.coalesce(func.sum(GameSession.player_count), 0),
            # 优先汇总 session_players 实际每人扣费（含专属茶水），兜底乘以场次默认单价
            func.coalesce(
                func.sum(
                    func.coalesce(
                        sp_tea.c.tea_total,
                        GameSession.tea_fee_cents * GameSession.player_count,
                    )
                ),
                0,
            ),
        )
        .outerjoin(sp_tea, sp_tea.c.session_id == GameSession.id)
        .where(
            GameSession.merchant_id == merchant_id,
            GameSession.voided_at.is_(None),
            GameSession.skip_tea.is_(False),
            GameSession.played_at >= start_text,
            GameSession.played_at <= end_text,
        )
        .group_by(GameSession.operator_id)
    ).all()
    for user_id, count, times, tea in game_rows:
        item = bucket(user_id)
        item["session_count"] = int(count)
        item["player_times"] = int(times)
        item["tea_cents"] = int(tea)

    effective_op = (
        case(
            (
                LedgerEntry.reason == "add_deposit",
                func.coalesce(LedgerEntry.summary_operator_id, LedgerEntry.operator_id),
            ),
            else_=LedgerEntry.operator_id,
        )
        if use_summary_operator
        else LedgerEntry.operator_id
    )
    # 排除「发工资」和「撤销工资」产生的押金流水，避免纯发薪账号或店长发薪动作污染收/退押金与现金差额
    is_salary_pay = exists(
        select(1).where(
            SalaryPayment.merchant_id == merchant_id,
            SalaryPayment.ledger_entry_id == LedgerEntry.id,
        )
    )
    is_salary_void = and_(
        LedgerEntry.reason == "refund",
        exists(
            select(1).where(
                SalaryPayment.merchant_id == merchant_id,
                SalaryPayment.player_id == LedgerEntry.player_id,
                SalaryPayment.amount_cents == LedgerEntry.amount_cents,
                SalaryPayment.voided_at.is_not(None),
                LedgerEntry.note.like(
                    literal("撤销工资 ").concat(SalaryPayment.wage_date).concat("%")
                ),
            )
        ),
    )

    is_checkin_reward = exists(
        select(1).where(
            CheckinReward.merchant_id == merchant_id,
            CheckinReward.ledger_entry_id == LedgerEntry.id,
        )
    )
    is_lottery_reward = exists(
        select(1).where(
            LotteryDraw.merchant_id == merchant_id,
            LotteryDraw.ledger_entry_id == LedgerEntry.id,
        )
    )

    cash_rows = session.execute(
        select(
            effective_op.label("effective_operator_id"),
            LedgerEntry.reason,
            func.coalesce(func.sum(LedgerEntry.amount_cents), 0),
        )
        .where(
            LedgerEntry.merchant_id == merchant_id,
            LedgerEntry.reason.in_(CASH_REASONS),
            LedgerEntry.created_at >= start_text,
            LedgerEntry.created_at <= end_text,
            not_(is_salary_pay),
            not_(is_salary_void),
            not_(is_checkin_reward),
            not_(is_lottery_reward),
        )
        .group_by(effective_op, LedgerEntry.reason)
    ).all()
    for user_id, reason, amount in cash_rows:
        item = bucket(user_id)
        item["add_deposit_cents" if reason == "add_deposit" else "refund_cents"] = int(amount)

    users = {
        user.id: user
        for user in session.scalars(select(User).where(User.merchant_id == merchant_id))
    }

    rows: list[dict] = []
    for user_id, item in buckets.items():
        user = users.get(user_id)
        if user is None or (exclude_hidden and bool(user.hide_in_dashboard)):
            continue
        user_rate = effective_dividend_rate(user.dividend_rate_percent, rate)
        dividend = dividend_by_mode(
            item["session_count"],
            item["tea_cents"],
            mode,
            user_rate,
            fixed,
        )
        row_data: dict = {
            "user": user_brief(user),
            "session_count": item["session_count"],
            "player_times": item["player_times"],
            "tea_cents": item["tea_cents"],
            "add_deposit_cents": item["add_deposit_cents"],
            "refund_cents": item["refund_cents"],
            "cash_diff_cents": item["add_deposit_cents"] - item["refund_cents"],
            "dividend_cents": dividend,
            "salary_pay_method": (
                "wechat" if user.salary_pay_method == "wechat" else "deposit"
            ),
        }
        if include_rate_meta:
            row_data["dividend_rate_percent"] = user_rate
            row_data["dividend_rate_custom"] = user.dividend_rate_percent is not None
        rows.append(row_data)

    # 没开过局但还在职的店员也列出来，方便对账
    for user_id, user in users.items():
        if user_id in buckets or not user.is_active or (exclude_hidden and bool(user.hide_in_dashboard)):
            continue
        user_rate = effective_dividend_rate(user.dividend_rate_percent, rate)
        row_data = {
            "user": user_brief(user),
            "session_count": 0,
            "player_times": 0,
            "tea_cents": 0,
            "add_deposit_cents": 0,
            "refund_cents": 0,
            "cash_diff_cents": 0,
            "dividend_cents": 0,
            "salary_pay_method": (
                "wechat" if user.salary_pay_method == "wechat" else "deposit"
            ),
        }
        if include_rate_meta:
            row_data["dividend_rate_percent"] = user_rate
            row_data["dividend_rate_custom"] = user.dividend_rate_percent is not None
        rows.append(row_data)

    rows.sort(key=lambda row: (-row["cash_diff_cents"], -row["session_count"], row["user"]["id"]))

    top_rate = rate
    if only_user_id is not None:
        rows = [row for row in rows if row["user"] and int(row["user"]["id"]) == int(only_user_id)]
        target_user = users.get(int(only_user_id))
        top_rate = (
            effective_dividend_rate(target_user.dividend_rate_percent, rate)
            if target_user is not None
            else rate
        )

    totals = {
        "session_count": sum(row["session_count"] for row in rows),
        "player_times": sum(row["player_times"] for row in rows),
        "tea_cents": sum(row["tea_cents"] for row in rows),
        "add_deposit_cents": sum(row["add_deposit_cents"] for row in rows),
        "refund_cents": sum(row["refund_cents"] for row in rows),
        "cash_diff_cents": sum(row["cash_diff_cents"] for row in rows),
        "dividend_cents": sum(row["dividend_cents"] for row in rows),
    }

    today_text = now_cn().date().isoformat()
    payload: dict = {
        "date_from": date_from or today_text,
        "date_to": date_to or today_text,
        "start_text": start_text,
        "end_text": end_text,
        "rows": rows,
        "totals": totals,
    }
    if include_rate_meta:
        payload["dividend_mode"] = mode
        payload["dividend_rate_percent"] = top_rate
        payload["dividend_fixed_cents"] = fixed
    return payload


def account_maintenance_summary(
    session: Session,
    merchant_id: int,
    date_from: str | None = None,
    date_to: str | None = None,
    *,
    only_user_id: int | None = None,
) -> dict:
    """统计玩家段位位置（account）的覆盖率与各管理员/店员维护人数。"""
    start_text, end_text = parse_bounds(date_from, date_to)
    has_account = func.trim(func.coalesce(Player.account, "")) != ""
    in_period = and_(
        Player.account_updated_at.is_not(None),
        Player.account_updated_at >= start_text,
        Player.account_updated_at <= end_text,
    )

    agg = session.execute(
        select(
            func.count(),
            func.coalesce(func.sum(case((has_account, 1), else_=0)), 0),
            func.coalesce(
                func.sum(case((and_(has_account, in_period), 1), else_=0)), 0
            ),
        )
        .select_from(Player)
        .where(
            Player.merchant_id == merchant_id,
            Player.deleted_at.is_(None),
        )
    ).one()
    total_players = int(agg[0] or 0)
    filled_count = int(agg[1] or 0)
    missing_count = max(0, total_players - filled_count)
    period_filled_count = int(agg[2] or 0)

    maintainer_col = func.coalesce(Player.account_updated_by, Player.creator_id)
    grouped = session.execute(
        select(
            maintainer_col.label("uid"),
            func.count(),
            func.coalesce(func.sum(case((in_period, 1), else_=0)), 0),
            func.max(func.coalesce(Player.account_updated_at, Player.updated_at)),
        )
        .where(
            Player.merchant_id == merchant_id,
            Player.deleted_at.is_(None),
            has_account,
        )
        .group_by(maintainer_col)
    ).all()

    users = {
        int(u.id): u
        for u in session.scalars(select(User).where(User.merchant_id == merchant_id))
    }

    rows: list[dict] = []
    for uid, total_cnt, period_cnt, last_at in grouped:
        if uid is None:
            continue
        user = users.get(int(uid))
        if user is None:
            continue
        if only_user_id is not None and int(user.id) != int(only_user_id):
            continue
        rows.append(
            {
                "user": {**(user_brief(user) or {}), "role": user.role},
                "total_count": int(total_cnt or 0),
                "period_count": int(period_cnt or 0),
                "last_updated_at": last_at or None,
            }
        )

    rows.sort(
        key=lambda row: (
            -row["total_count"],
            -row["period_count"],
            row["user"]["id"],
        )
    )

    today_text = now_cn().date().isoformat()
    return {
        "date_from": date_from or today_text,
        "date_to": date_to or today_text,
        "total_players": total_players,
        "filled_count": filled_count,
        "missing_count": missing_count,
        "period_filled_count": period_filled_count,
        "rows": rows,
    }


def since_last_pay_window(
    session: Session, merchant_id: int, now_dt: datetime | None = None
) -> dict:
    """店员「看一下上次发薪时间到现在我的汇总」建议区间。

    - 起点：本店最近一次未撤销发薪的 period_end + 1 秒（与「续接上次发薪」一致）；
      暂无未撤销发薪记录时回落到昨天 08:00:00。
    - 终点：当前时间（若起点已晚于当前时间，取起点避免起止倒挂）。
    - 不返回早晚班交接事件或他人发薪信息，严格最小暴露。
    """
    now_cn_dt = (now_dt or now_cn()).astimezone(CN_TZ).replace(microsecond=0)
    today = now_cn_dt.date()
    default_start = datetime(today.year, today.month, today.day, 8, 0, tzinfo=CN_TZ) - timedelta(
        days=1
    )

    anchor_end = session.scalar(
        select(func.max(SalaryPayment.period_end)).where(
            SalaryPayment.merchant_id == merchant_id,
            SalaryPayment.voided_at.is_(None),
        )
    )

    start_dt: datetime | None = None
    source = "default"
    if anchor_end:
        try:
            start_dt = parse_text(anchor_end) + timedelta(seconds=1)
        except ValueError:
            start_dt = None
        else:
            source = "last_paid"
    if start_dt is None:
        start_dt = default_start

    end_dt = max(start_dt, now_cn_dt)
    return {
        "start": start_dt.strftime("%Y-%m-%dT%H:%M:%S"),
        "end": end_dt.strftime("%Y-%m-%dT%H:%M:%S"),
        "source": source,
        "anchor_end": anchor_end,
    }

"""玩家端幸运抽奖业务：九宫格固定 8 格奖池、权重随机、总库存与每日限量、现金自动入账记支出、实物核销记支出。"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import secrets

from sqlalchemy import case, desc, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.deps import Actor, PlayerActor
from app.errors import AppError, ForbiddenError, NotFoundError
from app.models import (
    GameSession,
    LotteryConfig,
    LotteryDraw,
    LotteryGrant,
    LotteryPrize,
    Merchant,
    Player,
    SessionPlayer,
    User,
)
from app.serializers import user_brief
from app.services import channel_finance, deposits
from app.services.audit import write_audit
from app.timeutil import CN_TZ, now_cn, now_text

SLOT_COUNT = 8
VALID_PRIZE_TYPES = ("empty", "deposit", "custom")
VALID_DRAW_STATUSES = ("fulfilled", "pending", "redeemed")


def _format_yuan(cents: int) -> str:
    return f"{int(cents) / 100:.2f}".rstrip("0").rstrip(".")


def _parse_day(raw: str | None) -> str:
    text = (raw or "").strip()
    if len(text) != 10:
        raise AppError("日期格式不正确，应为 YYYY-MM-DD")
    try:
        date.fromisoformat(text)
    except ValueError as exc:
        raise AppError("日期格式不正确，应为 YYYY-MM-DD") from exc
    return text


def lottery_day_for_dt(dt: datetime, reset_hour: int = 0) -> str:
    """按门店重置整点计算东八区所属抽奖日（如 reset_hour=8 时凌晨 02:30 算前一天）。"""
    shifted = dt.astimezone(CN_TZ) - timedelta(hours=int(reset_hour))
    return shifted.date().isoformat()


def day_window_bounds(lottery_day: str, reset_hour: int = 0) -> tuple[str, str]:
    """返回指定抽奖日对应的闭区间 ISO 文本 [start, end]（东八区，精确到秒）。"""
    day_obj = date.fromisoformat(lottery_day)
    start_dt = datetime(
        day_obj.year,
        day_obj.month,
        day_obj.day,
        int(reset_hour),
        0,
        0,
        tzinfo=CN_TZ,
    )
    end_dt = start_dt + timedelta(days=1) - timedelta(seconds=1)
    return start_dt.isoformat(timespec="seconds"), end_dt.isoformat(timespec="seconds")


def _default_reward_operator(session: Session, merchant_id: int) -> User | None:
    """默认优先取本店开启「发工资」权限的活跃管理员，其次取任意活跃管理员。"""
    payer = session.scalar(
        select(User)
        .where(
            User.merchant_id == merchant_id,
            User.is_superadmin.is_(False),
            User.deleted_at.is_(None),
            User.role == "admin",
            User.is_active.is_(True),
            User.can_pay_salary.is_(True),
        )
        .order_by(User.id.asc())
        .limit(1)
    )
    if payer is not None:
        return payer
    return session.scalar(
        select(User)
        .where(
            User.merchant_id == merchant_id,
            User.is_superadmin.is_(False),
            User.deleted_at.is_(None),
            User.role == "admin",
            User.is_active.is_(True),
        )
        .order_by(User.id.asc())
        .limit(1)
    )


def _resolve_reward_actor(
    session: Session,
    merchant_id: int,
    config: LotteryConfig,
) -> Actor:
    user: User | None = None
    if config.reward_operator_id:
        candidate = session.get(User, int(config.reward_operator_id))
        if (
            candidate is not None
            and int(candidate.merchant_id) == merchant_id
            and candidate.deleted_at is None
            and candidate.is_active
        ):
            user = candidate
    if user is None:
        user = _default_reward_operator(session, merchant_id)
    if user is None:
        raise AppError("门店暂无可用的发奖经办账号，请联系管理员在抽奖设置中指定")

    merchant = session.get(Merchant, merchant_id)
    return Actor(
        id=int(user.id),
        username=user.username,
        display_name=user.display_name,
        role=user.role,
        merchant_id=merchant_id,
        merchant_name=merchant.name if merchant else "",
        is_superadmin=bool(user.is_superadmin),
        can_edit_ledger_operator=bool(user.can_edit_ledger_operator),
        can_pay_salary=bool(user.can_pay_salary),
    )


def _serialize_config(
    session: Session, merchant_id: int, config: LotteryConfig | None
) -> dict:
    if config is None:
        default_op = _default_reward_operator(session, merchant_id)
        return {
            "enabled": False,
            "min_games": 7,
            "max_draws_per_day": None,
            "reset_hour": 0,
            "reward_operator_id": int(default_op.id) if default_op else None,
            "reward_operator": user_brief(default_op),
            "show_probability": True,
            "show_winners": True,
            "updated_by": None,
            "updated_at": "",
        }
    op = (
        session.get(User, int(config.reward_operator_id))
        if config.reward_operator_id
        else None
    )
    updater = session.get(User, int(config.updated_by)) if config.updated_by else None
    return {
        "enabled": bool(config.enabled),
        "min_games": int(config.min_games),
        "max_draws_per_day": int(config.max_draws_per_day)
        if config.max_draws_per_day is not None
        else None,
        "reset_hour": int(config.reset_hour),
        "reward_operator_id": int(config.reward_operator_id)
        if config.reward_operator_id
        else None,
        "reward_operator": user_brief(op),
        "show_probability": bool(config.show_probability),
        "show_winners": bool(config.show_winners),
        "updated_by": user_brief(updater),
        "updated_at": config.updated_at or "",
    }


def _daily_used_map(
    session: Session, merchant_id: int, lottery_day: str
) -> dict[int, int]:
    rows = session.execute(
        select(LotteryDraw.prize_id, func.count())
        .where(
            LotteryDraw.merchant_id == merchant_id,
            LotteryDraw.lottery_day == lottery_day,
            LotteryDraw.prize_id.is_not(None),
        )
        .group_by(LotteryDraw.prize_id)
    ).all()
    return {int(pid): int(cnt) for pid, cnt in rows if pid is not None}


def _slot_is_active(row: LotteryPrize | None) -> bool:
    return bool(
        row is not None
        and row.enabled
        and int(row.weight) > 0
        and (row.name or "").strip()
    )


def _compute_slot_stock(
    row: LotteryPrize | None, daily_used: int
) -> tuple[int | None, int | None, int | None, bool]:
    if row is None or row.prize_type == "empty":
        return None, None, None, False
    total_rem = (
        max(0, int(row.stock_total) - int(row.stock_used))
        if row.stock_total is not None
        else None
    )
    daily_rem = (
        max(0, int(row.daily_limit) - int(daily_used))
        if row.daily_limit is not None
        else None
    )
    candidates = [v for v in (total_rem, daily_rem) if v is not None]
    remaining = min(candidates) if candidates else None
    is_sold_out = remaining == 0 if remaining is not None else False
    return total_rem, daily_rem, remaining, is_sold_out


def _build_slots(
    session: Session,
    merchant_id: int,
    lottery_day: str,
    *,
    for_player: bool = False,
    show_probability: bool = True,
) -> tuple[list[dict], list[LotteryPrize | None], dict[int, int], bool]:
    """返回 8 格标准化展示数据、ORM 对象数组、当日已用映射、以及当前奖池是否全部耗尽。"""
    rows = list(
        session.scalars(
            select(LotteryPrize)
            .where(LotteryPrize.merchant_id == merchant_id)
            .order_by(LotteryPrize.slot_index.asc())
        )
    )
    by_index: dict[int, LotteryPrize] = {int(r.slot_index): r for r in rows}
    daily_used_by_prize = _daily_used_map(session, merchant_id, lottery_day)

    ordered_rows: list[LotteryPrize | None] = [by_index.get(i) for i in range(SLOT_COUNT)]
    active_weights = [
        int(r.weight) if _slot_is_active(r) else 0 for r in ordered_rows
    ]
    total_weight = sum(active_weights)

    has_available_prize = False
    slots: list[dict] = []
    for idx in range(SLOT_COUNT):
        row = ordered_rows[idx]
        active = _slot_is_active(row)
        prize_id = int(row.id) if row is not None else None
        daily_used = daily_used_by_prize.get(prize_id, 0) if prize_id is not None else 0
        total_rem, daily_rem, remaining, is_sold_out = _compute_slot_stock(row, daily_used)
        if active and not is_sold_out:
            has_available_prize = True

        prob = (
            round(active_weights[idx] * 100.0 / total_weight, 2)
            if active and total_weight > 0
            else 0.0
        )

        if for_player:
            item: dict = {
                "slot_index": idx,
                "name": (row.name if row is not None else "") or "",
                "prize_type": row.prize_type if row is not None else "empty",
                "amount_cents": int(row.amount_cents)
                if row is not None and row.prize_type == "deposit"
                else 0,
                "enabled": active,
                "is_sold_out": bool(active and is_sold_out),
            }
            if show_probability:
                item["probability_percent"] = prob
                item["remaining"] = remaining if active else None
            slots.append(item)
        else:
            slots.append(
                {
                    "id": prize_id,
                    "slot_index": idx,
                    "name": (row.name if row is not None else "") or "",
                    "prize_type": row.prize_type if row is not None else "empty",
                    "amount_cents": int(row.amount_cents)
                    if row is not None and row.prize_type == "deposit"
                    else 0,
                    "weight": int(row.weight) if row is not None else 0,
                    "enabled": bool(row.enabled) if row is not None else False,
                    "active": active,
                    "stock_total": int(row.stock_total)
                    if row is not None and row.stock_total is not None
                    else None,
                    "stock_used": int(row.stock_used) if row is not None else 0,
                    "daily_limit": int(row.daily_limit)
                    if row is not None and row.daily_limit is not None
                    else None,
                    "daily_used": daily_used,
                    "total_remaining": total_rem,
                    "daily_remaining": daily_rem,
                    "remaining": remaining,
                    "is_sold_out": bool(active and is_sold_out),
                    "probability_percent": prob,
                    "updated_at": row.updated_at if row is not None else "",
                }
            )

    pool_exhausted = total_weight == 0 or not has_available_prize
    return slots, ordered_rows, daily_used_by_prize, pool_exhausted


def count_qualifying_games(
    session: Session,
    merchant_id: int,
    player_id: int,
    lottery_day: str,
    reset_hour: int,
) -> int:
    """统计指定抽奖日内实扣茶水的未撤回对局数（不含 skip_tea=1 纯清包与 0 茶水/免茶水）。"""
    start_text, end_text = day_window_bounds(lottery_day, reset_hour)
    count = session.scalar(
        select(func.count(func.distinct(GameSession.id)))
        .join(SessionPlayer, SessionPlayer.session_id == GameSession.id)
        .where(
            GameSession.merchant_id == merchant_id,
            GameSession.voided_at.is_(None),
            GameSession.skip_tea.is_(False),
            GameSession.played_at >= start_text,
            GameSession.played_at <= end_text,
            SessionPlayer.player_id == player_id,
            SessionPlayer.tea_fee_cents > 0,
        )
    )
    return int(count or 0)


def _serialize_draw_row(
    row: LotteryDraw,
    *,
    players_map: dict[int, Player],
    users_map: dict[int, User],
    include_admin_fields: bool = True,
) -> dict:
    player = players_map.get(int(row.player_id))
    data: dict = {
        "id": int(row.id),
        "lottery_day": row.lottery_day,
        "draw_seq": int(row.draw_seq or 1),
        "source": row.source or "game",
        "games_count": int(row.games_count),
        "slot_index": int(row.slot_index),
        "prize_name": row.prize_name,
        "prize_type": row.prize_type,
        "amount_cents": int(row.amount_cents),
        "status": row.status,
        "redeemed_at": row.redeemed_at,
        "redeem_note": row.redeem_note or "",
        "created_at": row.created_at,
    }
    if include_admin_fields:
        op = users_map.get(int(row.operator_id)) if row.operator_id else None
        redeemer = users_map.get(int(row.redeemed_by)) if row.redeemed_by else None
        data.update(
            {
                "player_id": int(row.player_id),
                "game_id": player.game_id if player else "已删除玩家",
                "prize_id": int(row.prize_id) if row.prize_id is not None else None,
                "cost_cents": int(row.cost_cents),
                "ledger_entry_id": int(row.ledger_entry_id)
                if row.ledger_entry_id is not None
                else None,
                "channel_entry_id": int(row.channel_entry_id)
                if row.channel_entry_id is not None
                else None,
                "operator": user_brief(op),
                "redeemed_by": user_brief(redeemer),
            }
        )
    return data


def _recent_winners(
    session: Session, merchant_id: int, *, limit: int = 15
) -> list[dict]:
    """玩家端中奖播报（跳过谢谢参与，不透出 player_id/余额等敏感字段）。"""
    rows = list(
        session.scalars(
            select(LotteryDraw)
            .where(
                LotteryDraw.merchant_id == merchant_id,
                LotteryDraw.prize_type != "empty",
            )
            .order_by(desc(LotteryDraw.id))
            .limit(limit)
        )
    )
    if not rows:
        return []
    pids = {int(r.player_id) for r in rows}
    players_map = {
        int(p.id): p
        for p in session.scalars(select(Player).where(Player.id.in_(pids)))
    }
    return [
        {
            "id": int(r.id),
            "game_id": players_map[int(r.player_id)].game_id
            if int(r.player_id) in players_map
            else "神秘玩家",
            "prize_name": r.prize_name,
            "prize_type": r.prize_type,
            "amount_cents": int(r.amount_cents),
            "lottery_day": r.lottery_day,
            "created_at": r.created_at,
        }
        for r in rows
    ]


# ---------------------------------------------------------------- 门店管理端接口


def get_config(session: Session, merchant_id: int) -> dict:
    config = session.get(LotteryConfig, merchant_id)
    return _serialize_config(session, merchant_id, config)


def update_config(
    session: Session,
    actor: Actor,
    *,
    enabled: bool | None = None,
    min_games: int | None = None,
    max_draws_per_day: int | None = None,
    update_max_draws_per_day: bool = False,
    reset_hour: int | None = None,
    reward_operator_id: int | None = None,
    update_reward_operator: bool = False,
    show_probability: bool | None = None,
    show_winners: bool | None = None,
    ip: str = "",
) -> dict:
    if not actor.is_admin:
        raise ForbiddenError("只有门店管理员可以修改幸运抽奖设置")

    merchant_id = int(actor.merchant_id)
    stamp = now_text()
    config = session.get(LotteryConfig, merchant_id)
    if config is None:
        default_op = _default_reward_operator(session, merchant_id)
        config = LotteryConfig(
            merchant_id=merchant_id,
            enabled=False,
            min_games=7,
            max_draws_per_day=None,
            reset_hour=0,
            reward_operator_id=int(default_op.id) if default_op else actor.id,
            show_probability=True,
            show_winners=True,
            updated_by=actor.id,
            updated_at=stamp,
        )
        session.add(config)
        session.flush()

    changes: list[str] = []
    if enabled is not None:
        if enabled:
            prize_rows = list(
                session.scalars(
                    select(LotteryPrize).where(LotteryPrize.merchant_id == merchant_id)
                )
            )
            if not any(_slot_is_active(r) for r in prize_rows):
                raise AppError("请先在奖池中配置至少 1 个启用且权重 > 0 的奖品，再开启活动")
        config.enabled = bool(enabled)
        changes.append("开启活动" if enabled else "关闭活动")
    if min_games is not None:
        mg = int(min_games)
        if mg < 1 or mg > 50:
            raise AppError("每日对局门槛需在 1 ~ 50 局之间")
        config.min_games = mg
    if update_max_draws_per_day:
        if max_draws_per_day is None:
            config.max_draws_per_day = None
            changes.append("每日抽奖上限：不限")
        else:
            cap = int(max_draws_per_day)
            if cap < 1 or cap > 200:
                raise AppError("每日抽奖次数上限需在 1 ~ 200 之间或留空（不限）")
            config.max_draws_per_day = cap
            changes.append(f"每日抽奖上限：{cap} 次")
    if reset_hour is not None:
        rh = int(reset_hour)
        if rh < 0 or rh > 23:
            raise AppError("每日重置整点需在 0 ~ 23 之间")
        config.reset_hour = rh
        changes.append(f"重置时间 {rh:02d}:00")
    if update_reward_operator:
        if reward_operator_id is None:
            default_op = _default_reward_operator(session, merchant_id)
            config.reward_operator_id = int(default_op.id) if default_op else actor.id
        else:
            op = session.get(User, int(reward_operator_id))
            if (
                op is None
                or int(op.merchant_id) != merchant_id
                or op.is_superadmin
                or op.deleted_at is not None
                or not op.is_active
            ):
                raise AppError("发奖经办账号不存在或已停用")
            config.reward_operator_id = int(op.id)
            changes.append(f"发奖经办 {op.display_name or op.username}")
    if show_probability is not None:
        config.show_probability = bool(show_probability)
        changes.append("展示概率与库存" if show_probability else "隐藏概率与库存")
    if show_winners is not None:
        config.show_winners = bool(show_winners)
        changes.append("展示中奖播报" if show_winners else "隐藏中奖播报")

    config.updated_by = actor.id
    config.updated_at = stamp
    session.flush()

    write_audit(
        session,
        merchant_id=merchant_id,
        user_id=actor.id,
        action="update_lottery_config",
        target_type="lottery_config",
        target_id=merchant_id,
        detail="更新幸运抽奖设置：" + ("；".join(changes) if changes else "无变更"),
        ip=ip,
    )
    return _serialize_config(session, merchant_id, config)


def save_prizes(
    session: Session,
    actor: Actor,
    prizes_in: list[dict],
    *,
    ip: str = "",
) -> list[dict]:
    if not actor.is_admin:
        raise ForbiddenError("只有门店管理员可以配置抽奖奖池")

    if len(prizes_in) != SLOT_COUNT:
        raise AppError(f"九宫格固定为 {SLOT_COUNT} 个奖品槽位")

    seen_slots: set[int] = set()
    normalized: list[dict] = []
    for raw in prizes_in:
        idx = int(raw.get("slot_index", -1))
        if idx < 0 or idx >= SLOT_COUNT or idx in seen_slots:
            raise AppError("奖品槽位编号必须为不重复的 0 ~ 7")
        seen_slots.add(idx)

        prize_type = str(raw.get("prize_type") or "empty").strip()
        if prize_type not in VALID_PRIZE_TYPES:
            raise AppError(f"第 {idx + 1} 格奖品类型无效")

        name = (str(raw.get("name") or "")).strip()
        if len(name) > 24:
            raise AppError(f"第 {idx + 1} 格奖品名称不能超过 24 个字")
        if any(ch in name for ch in "\r\n\t"):
            raise AppError(f"第 {idx + 1} 格奖品名称不能包含换行")

        enabled = bool(raw.get("enabled", False))
        weight = int(raw.get("weight") or 0)
        amount_cents = int(raw.get("amount_cents") or 0)
        stock_total = raw.get("stock_total")
        daily_limit = raw.get("daily_limit")
        reset_stock_used = bool(raw.get("reset_stock_used", False))

        if weight < 0:
            raise AppError(f"第 {idx + 1} 格权重不能为负数")
        if prize_type == "deposit":
            if amount_cents < 0:
                raise AppError(f"第 {idx + 1} 格押金金额不能为负数")
        else:
            amount_cents = 0

        if prize_type == "empty":
            stock_total = None
            daily_limit = None
        else:
            if stock_total is not None and int(stock_total) < 0:
                raise AppError(f"第 {idx + 1} 格总库存不能为负数")
            if daily_limit is not None and int(daily_limit) < 0:
                raise AppError(f"第 {idx + 1} 格每日限量不能为负数")
            stock_total = int(stock_total) if stock_total is not None else None
            daily_limit = int(daily_limit) if daily_limit is not None else None

        if enabled:
            if not name:
                raise AppError(f"第 {idx + 1} 格已启用，请填写奖品名称")
            if weight <= 0:
                raise AppError(f"第 {idx + 1} 格已启用，权重需大于 0")
            if prize_type == "deposit" and amount_cents <= 0:
                raise AppError(f"第 {idx + 1} 格为现金押金奖品，金额需大于 0")

        normalized.append(
            {
                "slot_index": idx,
                "name": name,
                "prize_type": prize_type,
                "amount_cents": amount_cents,
                "weight": weight,
                "enabled": enabled,
                "stock_total": stock_total,
                "daily_limit": daily_limit,
                "reset_stock_used": reset_stock_used,
            }
        )

    merchant_id = int(actor.merchant_id)
    config = session.get(LotteryConfig, merchant_id)
    active_count = sum(1 for item in normalized if item["enabled"] and item["weight"] > 0)
    if config is not None and config.enabled and active_count == 0:
        raise AppError("当前活动处于开启状态，至少需要保留 1 个启用且权重 > 0 的奖品（或先关闭活动）")

    existing_rows = {
        int(r.slot_index): r
        for r in session.scalars(
            select(LotteryPrize).where(LotteryPrize.merchant_id == merchant_id)
        )
    }
    stamp = now_text()
    for item in normalized:
        row = existing_rows.get(item["slot_index"])
        if row is None:
            row = LotteryPrize(
                merchant_id=merchant_id,
                slot_index=item["slot_index"],
                name=item["name"],
                prize_type=item["prize_type"],
                amount_cents=item["amount_cents"],
                weight=item["weight"],
                enabled=item["enabled"],
                stock_total=item["stock_total"],
                stock_used=0,
                daily_limit=item["daily_limit"],
                updated_at=stamp,
            )
            session.add(row)
        else:
            row.name = item["name"]
            row.prize_type = item["prize_type"]
            row.amount_cents = item["amount_cents"]
            row.weight = item["weight"]
            row.enabled = item["enabled"]
            row.stock_total = item["stock_total"]
            row.daily_limit = item["daily_limit"]
            if item["reset_stock_used"]:
                row.stock_used = 0
            row.updated_at = stamp
    session.flush()

    summary_parts = [
        f"格{i['slot_index'] + 1}:{i['name']}(权重{i['weight']})"
        for i in sorted(normalized, key=lambda x: x["slot_index"])
        if i["enabled"]
    ]
    write_audit(
        session,
        merchant_id=merchant_id,
        user_id=actor.id,
        action="update_lottery_prizes",
        target_type="lottery_prizes",
        target_id=merchant_id,
        detail=f"更新幸运抽奖奖池（启用 {active_count} 格）："
        + ("、".join(summary_parts) if summary_parts else "已清空"),
        ip=ip,
    )

    reset_hour = int(config.reset_hour) if config is not None else 0
    today_day = lottery_day_for_dt(now_cn(), reset_hour)
    slots, _, _, _ = _build_slots(session, merchant_id, today_day, for_player=False)
    return slots


def list_overview(session: Session, merchant_id: int) -> dict:
    config_data = get_config(session, merchant_id)
    today_day = lottery_day_for_dt(now_cn(), int(config_data["reset_hour"]))

    operators = list(
        session.scalars(
            select(User)
            .where(
                User.merchant_id == merchant_id,
                User.is_superadmin.is_(False),
                User.deleted_at.is_(None),
                User.is_active.is_(True),
            )
            .order_by(desc(User.can_pay_salary), desc(User.role == "admin"), User.id.asc())
        )
    )

    slots, _, _, pool_exhausted = _build_slots(
        session, merchant_id, today_day, for_player=False
    )

    today_draws, today_wins, today_players = session.execute(
        select(
            func.count(LotteryDraw.id),
            func.coalesce(
                func.sum(case((LotteryDraw.prize_type != "empty", 1), else_=0)), 0
            ),
            func.count(func.distinct(LotteryDraw.player_id)),
        ).where(
            LotteryDraw.merchant_id == merchant_id,
            LotteryDraw.lottery_day == today_day,
        )
    ).one()

    total_draws, pending_count, total_deposit_cents, total_cost_cents = session.execute(
        select(
            func.count(LotteryDraw.id),
            func.coalesce(
                func.sum(case((LotteryDraw.status == "pending", 1), else_=0)), 0
            ),
            func.coalesce(
                func.sum(
                    case(
                        (LotteryDraw.prize_type == "deposit", LotteryDraw.amount_cents),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(func.sum(LotteryDraw.cost_cents), 0),
        ).where(LotteryDraw.merchant_id == merchant_id)
    ).one()

    bonus_draws_remaining_total = int(
        session.scalar(
            select(
                func.coalesce(
                    func.sum(LotteryGrant.count - LotteryGrant.used_count), 0
                )
            ).where(
                LotteryGrant.merchant_id == merchant_id,
                LotteryGrant.used_count < LotteryGrant.count,
            )
        )
        or 0
    )

    return {
        "config": config_data,
        "today_day": today_day,
        "pool_exhausted": pool_exhausted,
        "operators": [user_brief(u) for u in operators],
        "prizes": slots,
        "stats": {
            "today_draws": int(today_draws or 0),
            "today_wins": int(today_wins or 0),
            "today_players": int(today_players or 0),
            "total_draws": int(total_draws or 0),
            "pending_count": int(pending_count or 0),
            "total_deposit_cents": int(total_deposit_cents or 0),
            "total_cost_cents": int(total_cost_cents or 0),
            "bonus_draws_remaining_total": bonus_draws_remaining_total,
        },
    }


def _bonus_draws_remaining(
    session: Session, merchant_id: int, player_id: int
) -> int:
    total = session.scalar(
        select(
            func.coalesce(
                func.sum(LotteryGrant.count - LotteryGrant.used_count), 0
            )
        ).where(
            LotteryGrant.merchant_id == merchant_id,
            LotteryGrant.player_id == player_id,
            LotteryGrant.used_count < LotteryGrant.count,
        )
    )
    return int(total or 0)


def _serialize_grant_row(
    row: LotteryGrant,
    *,
    players_map: dict[int, Player],
    users_map: dict[int, User],
) -> dict:
    player = players_map.get(int(row.player_id))
    op = users_map.get(int(row.operator_id))
    cnt = int(row.count)
    used = int(row.used_count)
    return {
        "id": int(row.id),
        "player_id": int(row.player_id),
        "game_id": player.game_id if player else "已删除玩家",
        "count": cnt,
        "used_count": used,
        "remaining_count": max(0, cnt - used),
        "note": row.note or "",
        "operator": user_brief(op),
        "created_at": row.created_at,
    }


def create_grant(
    session: Session,
    actor: Actor,
    *,
    player_id: int,
    count: int,
    note: str = "",
    ip: str = "",
) -> dict:
    """管理员手动为玩家增加长期有效抽奖次数（不受每日上限限制，仅留痕不撤回）。"""
    if not actor.is_admin:
        raise ForbiddenError("只有门店管理员可以手动增加抽奖次数")

    merchant_id = int(actor.merchant_id)
    player = session.get(Player, int(player_id))
    if (
        player is None
        or int(player.merchant_id) != merchant_id
        or player.deleted_at is not None
    ):
        raise NotFoundError("找不到该玩家")
    if player.is_blacklisted:
        raise AppError("黑名单玩家无法获赠抽奖次数")

    cnt = int(count or 0)
    if cnt < 1 or cnt > 100:
        raise AppError("每次赠送次数需在 1 ~ 100 之间")

    clean_note = (note or "").strip()[:200]
    stamp = now_text()
    grant = LotteryGrant(
        merchant_id=merchant_id,
        player_id=int(player.id),
        count=cnt,
        used_count=0,
        note=clean_note,
        operator_id=actor.id,
        created_at=stamp,
    )
    session.add(grant)
    session.flush()

    write_audit(
        session,
        merchant_id=merchant_id,
        user_id=actor.id,
        action="lottery_manual_grant",
        target_type="player",
        target_id=int(player.id),
        detail=(
            f"手动赠送抽奖次数：{player.game_id} +{cnt} 次（长期有效）"
            + (f"（备注：{clean_note}）" if clean_note else "")
        ),
        ip=ip,
    )
    op = session.get(User, int(actor.id))
    users_map = {int(op.id): op} if op else {}
    return _serialize_grant_row(
        grant, players_map={int(player.id): player}, users_map=users_map
    )


def list_grants(
    session: Session,
    merchant_id: int,
    *,
    q: str = "",
    page: int = 1,
    page_size: int = 30,
) -> dict:
    conds = [LotteryGrant.merchant_id == merchant_id]
    keyword = (q or "").strip()
    stmt = select(LotteryGrant).where(*conds)
    count_stmt = select(func.count()).select_from(LotteryGrant).where(*conds)
    if keyword:
        player_sub = select(Player.id).where(
            Player.merchant_id == merchant_id,
            Player.game_id.contains(keyword),
        )
        kw_cond = or_(
            LotteryGrant.note.contains(keyword),
            LotteryGrant.player_id.in_(player_sub),
        )
        stmt = stmt.where(kw_cond)
        count_stmt = count_stmt.where(kw_cond)

    total = int(session.scalar(count_stmt) or 0)
    if total == 0:
        return {"items": [], "total": 0, "page": page, "page_size": page_size}

    rows = list(
        session.scalars(
            stmt.order_by(desc(LotteryGrant.id))
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    pids = {int(r.player_id) for r in rows}
    uids = {int(r.operator_id) for r in rows}
    players_map = {
        int(p.id): p
        for p in session.scalars(select(Player).where(Player.id.in_(pids)))
    }
    users_map = {
        int(u.id): u
        for u in session.scalars(select(User).where(User.id.in_(uids)))
    }
    return {
        "items": [
            _serialize_grant_row(r, players_map=players_map, users_map=users_map)
            for r in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def list_draws(
    session: Session,
    merchant_id: int,
    *,
    lottery_day: str | None = None,
    status: str | None = None,
    prize_type: str | None = None,
    q: str = "",
    page: int = 1,
    page_size: int = 30,
) -> dict:
    conds = [LotteryDraw.merchant_id == merchant_id]
    if lottery_day and lottery_day.strip():
        conds.append(LotteryDraw.lottery_day == _parse_day(lottery_day))
    if status and status.strip() and status.strip() != "all":
        st = status.strip()
        if st not in VALID_DRAW_STATUSES:
            raise AppError("状态筛选参数无效")
        conds.append(LotteryDraw.status == st)
    if prize_type and prize_type.strip() and prize_type.strip() != "all":
        pt = prize_type.strip()
        if pt not in VALID_PRIZE_TYPES:
            raise AppError("奖品类型筛选参数无效")
        conds.append(LotteryDraw.prize_type == pt)

    keyword = (q or "").strip()
    stmt = select(LotteryDraw).where(*conds)
    count_stmt = select(func.count()).select_from(LotteryDraw).where(*conds)
    if keyword:
        player_sub = select(Player.id).where(
            Player.merchant_id == merchant_id,
            Player.game_id.contains(keyword),
        )
        kw_cond = or_(
            LotteryDraw.prize_name.contains(keyword),
            LotteryDraw.player_id.in_(player_sub),
        )
        stmt = stmt.where(kw_cond)
        count_stmt = count_stmt.where(kw_cond)

    total = int(session.scalar(count_stmt) or 0)
    if total == 0:
        return {"items": [], "total": 0, "page": page, "page_size": page_size}

    rows = list(
        session.scalars(
            stmt.order_by(desc(LotteryDraw.id))
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    pids = {int(r.player_id) for r in rows}
    uids = {
        int(uid)
        for r in rows
        for uid in (r.operator_id, r.redeemed_by)
        if uid is not None
    }
    players_map = {
        int(p.id): p
        for p in session.scalars(select(Player).where(Player.id.in_(pids)))
    }
    users_map = (
        {
            int(u.id): u
            for u in session.scalars(select(User).where(User.id.in_(uids)))
        }
        if uids
        else {}
    )
    return {
        "items": [
            _serialize_draw_row(
                r,
                players_map=players_map,
                users_map=users_map,
                include_admin_fields=True,
            )
            for r in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def redeem_draw(
    session: Session,
    actor: Actor,
    draw_id: int,
    *,
    cost_cents: int = 0,
    note: str = "",
    ip: str = "",
) -> dict:
    """管理员核销实物/自定义中奖记录；cost_cents > 0 时同事务自动记一笔频道支出。"""
    if not actor.is_admin:
        raise ForbiddenError("只有门店管理员可以核销实物奖品")

    merchant_id = int(actor.merchant_id)
    draw = session.get(LotteryDraw, int(draw_id))
    if draw is None or int(draw.merchant_id) != merchant_id:
        raise NotFoundError("找不到该抽奖记录")
    if draw.prize_type != "custom":
        raise AppError("只有实物/自定义奖品需要核销")
    if draw.status == "redeemed":
        raise AppError("该奖品已核销，请勿重复操作")

    cost = int(cost_cents or 0)
    if cost < 0 or cost > 100_000_000:
        raise AppError("成本金额不正确")

    clean_note = (note or "").strip()[:200]
    player = session.get(Player, int(draw.player_id))
    game_id = player.game_id if player else f"玩家#{draw.player_id}"

    if cost > 0:
        reason = f"幸运抽奖核销 · {game_id} · {draw.prize_name}"
        if clean_note:
            reason = f"{reason}（{clean_note}）"
        cf_res = channel_finance.create_entry(
            session,
            actor,
            kind="expense",
            amount_cents=cost,
            occurred_on=now_cn().date().isoformat(),
            reason=reason[:300],
            handler_name=game_id,
            ip=ip,
        )
        draw.channel_entry_id = int(cf_res["id"])
        draw.cost_cents = cost

    draw.status = "redeemed"
    draw.redeemed_at = now_text()
    draw.redeemed_by = actor.id
    draw.redeem_note = clean_note
    session.flush()

    write_audit(
        session,
        merchant_id=merchant_id,
        user_id=actor.id,
        action="lottery_redeem",
        target_type="lottery_draw",
        target_id=int(draw.id),
        detail=(
            f"核销幸运抽奖：{game_id} · {draw.prize_name}"
            + (f"，成本 ¥{_format_yuan(cost)} 已记频道支出" if cost > 0 else "（未记支出）")
            + (f"（备注：{clean_note}）" if clean_note else "")
        ),
        ip=ip,
    )

    uids = {int(u) for u in (draw.operator_id, draw.redeemed_by) if u is not None}
    users_map = {
        int(u.id): u
        for u in session.scalars(select(User).where(User.id.in_(uids)))
    }
    players_map = {int(player.id): player} if player else {}
    return _serialize_draw_row(
        draw,
        players_map=players_map,
        users_map=users_map,
        include_admin_fields=True,
    )


# ---------------------------------------------------------------- 玩家端接口


def get_player_status(
    session: Session, merchant_id: int, player_id: int
) -> dict:
    config = session.get(LotteryConfig, merchant_id)
    if config is None or not config.enabled:
        return {"enabled": False}

    player = session.get(Player, int(player_id))
    if (
        player is None
        or int(player.merchant_id) != merchant_id
        or player.deleted_at is not None
        or player.is_blacklisted
    ):
        return {"enabled": False}

    reset_hour = int(config.reset_hour)
    max_draws_per_day = (
        int(config.max_draws_per_day) if config.max_draws_per_day is not None else None
    )
    show_prob = bool(config.show_probability)
    show_winners = bool(config.show_winners)
    today_day = lottery_day_for_dt(now_cn(), reset_hour)

    games_today = count_qualifying_games(
        session, merchant_id, int(player.id), today_day, reset_hour
    )
    today_draws_count = int(
        session.scalar(
            select(func.count(LotteryDraw.id)).where(
                LotteryDraw.merchant_id == merchant_id,
                LotteryDraw.player_id == int(player.id),
                LotteryDraw.lottery_day == today_day,
            )
        )
        or 0
    )
    game_drawn_today = int(
        session.scalar(
            select(func.count(LotteryDraw.id)).where(
                LotteryDraw.merchant_id == merchant_id,
                LotteryDraw.player_id == int(player.id),
                LotteryDraw.lottery_day == today_day,
                LotteryDraw.source == "game",
            )
        )
        or 0
    )
    bonus_draws_remaining = _bonus_draws_remaining(
        session, merchant_id, int(player.id)
    )
    today_draw_row = session.scalar(
        select(LotteryDraw)
        .where(
            LotteryDraw.merchant_id == merchant_id,
            LotteryDraw.player_id == int(player.id),
            LotteryDraw.lottery_day == today_day,
        )
        .order_by(desc(LotteryDraw.id))
        .limit(1)
    )
    slots, _, _, pool_exhausted = _build_slots(
        session,
        merchant_id,
        today_day,
        for_player=True,
        show_probability=show_prob,
    )

    my_draw_rows = list(
        session.scalars(
            select(LotteryDraw)
            .where(
                LotteryDraw.merchant_id == merchant_id,
                LotteryDraw.player_id == int(player.id),
            )
            .order_by(desc(LotteryDraw.id))
            .limit(50)
        )
    )
    total_chances_today = (
        games_today
        if max_draws_per_day is None
        else min(games_today, max_draws_per_day)
    )
    game_remaining_draws = max(0, total_chances_today - game_drawn_today)
    remaining_draws = game_remaining_draws + bonus_draws_remaining
    daily_cap_reached = (
        max_draws_per_day is not None
        and game_drawn_today >= max_draws_per_day
        and bonus_draws_remaining == 0
    )
    has_drawn_today = today_draws_count > 0
    can_draw = remaining_draws > 0 and (not pool_exhausted)

    return {
        "enabled": True,
        "min_games": 1,
        "max_draws_per_day": max_draws_per_day,
        "reset_hour": reset_hour,
        "reset_hint": f"每天 {reset_hour:02d}:00 重置（对局次数不跨天累加）",
        "lottery_day": today_day,
        "show_probability": show_prob,
        "show_winners": show_winners,
        "games_today": games_today,
        "today_draws_count": today_draws_count,
        "game_drawn_today": game_drawn_today,
        "game_remaining_draws": game_remaining_draws,
        "bonus_draws_remaining": bonus_draws_remaining,
        "total_chances_today": total_chances_today,
        "remaining_draws": remaining_draws,
        "daily_cap_reached": daily_cap_reached,
        "remaining_games": 0 if games_today > 0 else 1,
        "has_drawn_today": has_drawn_today,
        "pool_exhausted": pool_exhausted,
        "can_draw": can_draw,
        "today_draw": _serialize_draw_row(
            today_draw_row,
            players_map={},
            users_map={},
            include_admin_fields=False,
        )
        if today_draw_row is not None
        else None,
        "slots": slots,
        "recent_winners": _recent_winners(session, merchant_id, limit=15)
        if show_winners
        else [],
        "my_draws": [
            _serialize_draw_row(
                r,
                players_map={},
                users_map={},
                include_admin_fields=False,
            )
            for r in my_draw_rows
        ],
    }


def _pick_prize_slot(
    ordered_rows: list[LotteryPrize | None],
    daily_used_by_prize: dict[int, int],
) -> LotteryPrize:
    """按权重抽取奖品；缺货/达每日上限的权重自动落到「谢谢参与」格，避免挤到大奖。"""
    active_rows: list[LotteryPrize] = [
        r for r in ordered_rows if r is not None and _slot_is_active(r)
    ]
    if not active_rows:
        raise AppError("奖池暂未配置奖品，请联系店长设置")

    # 兜底槽位：优先选未售罄且已启用的「谢谢参与」（empty 本身无限量）
    fallback = next((r for r in active_rows if r.prize_type == "empty"), None)

    pool: dict[int, tuple[LotteryPrize, int]] = {}
    for row in active_rows:
        used = daily_used_by_prize.get(int(row.id), 0)
        _, _, _, is_sold_out = _compute_slot_stock(row, used)
        target = row if not is_sold_out else fallback
        if target is None:
            continue
        tid = int(target.id)
        prev = pool.get(tid)
        pool[tid] = (target, (prev[1] if prev else 0) + int(row.weight))

    total_effective = sum(w for _, w in pool.values())
    if total_effective <= 0:
        raise AppError("今日奖池已全部抽完，暂不消耗抽奖次数，请联系店长补货")

    pick = secrets.randbelow(total_effective)
    cursor = 0
    for target, w in pool.values():
        cursor += w
        if pick < cursor:
            return target
    # 理论不可达，兜底返回最后一个
    return next(reversed(pool.values()))[0]


def perform_draw(
    session: Session,
    player_actor: PlayerActor,
    *,
    ip: str = "",
) -> dict:
    """玩家执行当日抽奖：校验资格 → 随机中奖 → 防并发写记录 → 现金押金自动入账并记频道支出。"""
    merchant_id = int(player_actor.merchant_id)
    config = session.get(LotteryConfig, merchant_id)
    if config is None or not config.enabled:
        raise ForbiddenError("门店暂未开启幸运抽奖活动")

    player = session.get(Player, int(player_actor.id))
    if (
        player is None
        or int(player.merchant_id) != merchant_id
        or player.deleted_at is not None
    ):
        raise NotFoundError("玩家不存在")
    if player.is_blacklisted:
        raise ForbiddenError("当前账号暂不可参与抽奖")

    reset_hour = int(config.reset_hour)
    max_draws_per_day = (
        int(config.max_draws_per_day) if config.max_draws_per_day is not None else None
    )
    today_day = lottery_day_for_dt(now_cn(), reset_hour)

    games_today = count_qualifying_games(
        session, merchant_id, int(player.id), today_day, reset_hour
    )
    total_drawn_today = int(
        session.scalar(
            select(func.count(LotteryDraw.id)).where(
                LotteryDraw.merchant_id == merchant_id,
                LotteryDraw.player_id == int(player.id),
                LotteryDraw.lottery_day == today_day,
            )
        )
        or 0
    )
    game_drawn_today = int(
        session.scalar(
            select(func.count(LotteryDraw.id)).where(
                LotteryDraw.merchant_id == merchant_id,
                LotteryDraw.player_id == int(player.id),
                LotteryDraw.lottery_day == today_day,
                LotteryDraw.source == "game",
            )
        )
        or 0
    )
    total_chances_today = (
        games_today
        if max_draws_per_day is None
        else min(games_today, max_draws_per_day)
    )
    game_remaining_draws = max(0, total_chances_today - game_drawn_today)

    # 优先消耗当日会过期的对局次数；不足时再按 FIFO 消耗管理赠送的长期有效次数
    draw_source = "game"
    used_grant_id: int | None = None
    if game_remaining_draws <= 0:
        bonus_remaining = _bonus_draws_remaining(session, merchant_id, int(player.id))
        if bonus_remaining <= 0:
            if games_today <= 0:
                raise AppError("今日暂无有效对局，打 1 局即可抽 1 次（也可联系管理添加次数）")
            if max_draws_per_day is not None and game_drawn_today >= max_draws_per_day:
                raise AppError(
                    f"今日对局抽奖已达上限（{max_draws_per_day} 次），明天再来或联系管理添加"
                )
            raise AppError(
                f"今日 {games_today} 局的抽奖次数已用完（已抽 {game_drawn_today} 次），再打 1 局即可再抽"
            )
        grant_row = session.scalar(
            select(LotteryGrant)
            .where(
                LotteryGrant.merchant_id == merchant_id,
                LotteryGrant.player_id == int(player.id),
                LotteryGrant.used_count < LotteryGrant.count,
            )
            .order_by(LotteryGrant.id.asc())
            .limit(1)
        )
        if grant_row is None:
            raise AppError("赠送次数已用完，请刷新后再试")
        gres = session.execute(
            update(LotteryGrant)
            .where(
                LotteryGrant.id == grant_row.id,
                LotteryGrant.used_count < LotteryGrant.count,
            )
            .values(used_count=LotteryGrant.used_count + 1)
        )
        if gres.rowcount != 1:
            raise AppError("手慢了一步，赠送次数已变动，请刷新后再试")
        draw_source = "grant"
        used_grant_id = int(grant_row.id)

    next_seq = total_drawn_today + 1

    _, ordered_rows, daily_used_by_prize, pool_exhausted = _build_slots(
        session, merchant_id, today_day, for_player=True, show_probability=False
    )
    if pool_exhausted:
        raise AppError("今日奖池已全部抽完，暂不消耗抽奖次数，请联系店长补货")

    winner = _pick_prize_slot(ordered_rows, daily_used_by_prize)
    reward_actor: Actor | None = None
    if winner.prize_type == "deposit":
        # 在写库扣库存前先校验门店有可用的发奖经办账号
        reward_actor = _resolve_reward_actor(session, merchant_id, config)

    stamp = now_text()
    if winner.prize_type != "empty":
        stock_stmt = (
            update(LotteryPrize)
            .where(LotteryPrize.id == winner.id)
            .values(stock_used=LotteryPrize.stock_used + 1, updated_at=stamp)
        )
        if winner.stock_total is not None:
            stock_stmt = stock_stmt.where(
                LotteryPrize.stock_used < LotteryPrize.stock_total
            )
        res = session.execute(stock_stmt)
        if res.rowcount != 1:
            raise AppError("手慢了一步，该奖品刚刚被抽完，请再点一次试试")

    amount_cents = int(winner.amount_cents) if winner.prize_type == "deposit" else 0
    initial_status = "pending" if winner.prize_type == "custom" else "fulfilled"

    draw = LotteryDraw(
        merchant_id=merchant_id,
        player_id=int(player.id),
        lottery_day=today_day,
        draw_seq=next_seq,
        source=draw_source,
        grant_id=used_grant_id,
        games_count=games_today,
        prize_id=int(winner.id),
        slot_index=int(winner.slot_index),
        prize_name=winner.name,
        prize_type=winner.prize_type,
        amount_cents=amount_cents,
        cost_cents=amount_cents if winner.prize_type == "deposit" else 0,
        status=initial_status,
        operator_id=reward_actor.id if reward_actor is not None else None,
        created_at=stamp,
    )
    session.add(draw)
    try:
        session.flush()
    except IntegrityError as exc:
        raise AppError("手慢了一步，请刷新剩余抽奖次数后再试") from exc

    if winner.prize_type == "deposit" and reward_actor is not None:
        yuan_text = _format_yuan(amount_cents)
        dep_res = deposits.add_deposit(
            session,
            reward_actor,
            int(player.id),
            amount_cents,
            f"幸运抽奖 · {winner.name}",
            apply_campaign=False,
        )
        draw.ledger_entry_id = int(dep_res["entry"]["id"])

        cf_res = channel_finance.create_entry(
            session,
            reward_actor,
            kind="expense",
            amount_cents=amount_cents,
            occurred_on=today_day,
            reason=f"幸运抽奖 · {player.game_id} 抽中 {winner.name}",
            handler_name=player.game_id,
            ip=ip,
        )
        draw.channel_entry_id = int(cf_res["id"])
        session.flush()

        write_audit(
            session,
            merchant_id=merchant_id,
            user_id=reward_actor.id,
            action="lottery_auto_reward",
            target_type="player",
            target_id=int(player.id),
            detail=(
                f"幸运抽奖自动发奖：{player.game_id} 抽中 {winner.name}"
                f"（¥{yuan_text}，当日第 {next_seq} 次 / 共 {games_today} 局），已加押金并记频道支出"
            ),
            ip=ip,
        )

    status_payload = get_player_status(session, merchant_id, int(player.id))
    return {
        "draw": _serialize_draw_row(
            draw, players_map={}, users_map={}, include_admin_fields=False
        ),
        "deposit_cents": int(player.deposit_cents),
        "bonus_cents": int(player.bonus_cents),
        "total_balance_cents": int(player.deposit_cents) + int(player.bonus_cents),
        "status": status_payload,
    }

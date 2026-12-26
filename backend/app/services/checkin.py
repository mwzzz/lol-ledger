"""频道签到活动：按自然日连续正常扣茶水对局打卡，达标自动加现金押金并同步记频道支出。"""

from __future__ import annotations

from datetime import date, timedelta
import json

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.deps import Actor
from app.errors import AppError, ForbiddenError, NotFoundError
from app.models import (
    CheckinConfig,
    CheckinManualDay,
    CheckinReward,
    GameSession,
    Merchant,
    Player,
    SessionPlayer,
    User,
)
from app.serializers import user_brief
from app.services import channel_finance, deposits
from app.services.ai_matching import base_name
from app.services.audit import write_audit
from app.services.tool_lists import tea_free_name_keys
from app.timeutil import now_cn, now_text

DEFAULT_MILESTONES: tuple[dict[str, int], ...] = (
    {"days": 10, "reward_cents": 2800},
    {"days": 20, "reward_cents": 3800},
)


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


def _load_milestones(raw_json: str | None) -> list[dict[str, int]]:
    text = (raw_json or "").strip()
    if not text:
        return [dict(item) for item in DEFAULT_MILESTONES]
    try:
        parsed = json.loads(text)
    except ValueError:
        return [dict(item) for item in DEFAULT_MILESTONES]
    if not isinstance(parsed, list):
        return [dict(item) for item in DEFAULT_MILESTONES]

    items: list[dict[str, int]] = []
    seen_days: set[int] = set()
    for raw in parsed:
        if not isinstance(raw, dict):
            continue
        try:
            days = int(raw.get("days") or 0)
            cents = int(raw.get("reward_cents") or 0)
        except (TypeError, ValueError):
            continue
        if days <= 0 or cents <= 0 or days in seen_days:
            continue
        seen_days.add(days)
        items.append({"days": days, "reward_cents": cents})
    items.sort(key=lambda item: item["days"])
    return items or [dict(item) for item in DEFAULT_MILESTONES]


def _normalize_milestones(raw_items: list[dict]) -> list[dict[str, int]]:
    if not raw_items:
        raise AppError("至少配置一档连续打卡奖励")
    if len(raw_items) > 10:
        raise AppError("奖励档位最多配置 10 档")
    items: list[dict[str, int]] = []
    seen_days: set[int] = set()
    for raw in raw_items:
        days = int(raw.get("days") or 0)
        cents = int(raw.get("reward_cents") or 0)
        if days < 1 or days > 365:
            raise AppError("连续天数需在 1 ~ 365 之间")
        if cents <= 0 or cents > 100_000_000:
            raise AppError("奖励金额需大于 0")
        if days in seen_days:
            raise AppError(f"连续天数不能重复：{days} 天")
        seen_days.add(days)
        items.append({"days": days, "reward_cents": cents})
    items.sort(key=lambda item: item["days"])
    return items


def _default_reward_operator(session: Session, merchant_id: int) -> User | None:
    """默认优先取本店开启「发工资」权限的活跃管理员（如 gz），其次取任意活跃管理员。"""
    payer = session.scalar(
        select(User)
        .where(
            User.merchant_id == merchant_id,
            User.is_superadmin.is_(False),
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
            User.role == "admin",
            User.is_active.is_(True),
        )
        .order_by(User.id.asc())
        .limit(1)
    )


def _resolve_reward_actor(
    session: Session, merchant_id: int, config: CheckinConfig, fallback_actor: Actor
) -> Actor:
    user: User | None = None
    if config.reward_operator_id:
        candidate = session.get(User, int(config.reward_operator_id))
        if (
            candidate is not None
            and int(candidate.merchant_id) == merchant_id
            and candidate.is_active
        ):
            user = candidate
    if user is None:
        user = _default_reward_operator(session, merchant_id)
    if user is None:
        return fallback_actor

    merchant = session.get(Merchant, merchant_id)
    return Actor(
        id=int(user.id),
        username=user.username,
        display_name=user.display_name,
        role=user.role,
        merchant_id=merchant_id,
        merchant_name=merchant.name if merchant else fallback_actor.merchant_name,
        is_superadmin=bool(user.is_superadmin),
        can_edit_ledger_operator=bool(user.can_edit_ledger_operator),
        can_pay_salary=bool(user.can_pay_salary),
    )


def _serialize_config(
    session: Session, merchant_id: int, config: CheckinConfig | None
) -> dict:
    if config is None:
        default_op = _default_reward_operator(session, merchant_id)
        milestones = [dict(item) for item in DEFAULT_MILESTONES]
        return {
            "enabled": False,
            "start_date": now_cn().date().isoformat(),
            "reward_operator_id": int(default_op.id) if default_op else None,
            "reward_operator": user_brief(default_op),
            "milestones": milestones,
            "cycle_days": milestones[-1]["days"],
            "updated_by": None,
            "updated_at": None,
        }
    milestones = _load_milestones(config.milestones)
    op = (
        session.get(User, int(config.reward_operator_id))
        if config.reward_operator_id
        else None
    )
    updater = session.get(User, int(config.updated_by)) if config.updated_by else None
    return {
        "enabled": bool(config.enabled),
        "start_date": config.start_date or now_cn().date().isoformat(),
        "reward_operator_id": int(config.reward_operator_id)
        if config.reward_operator_id
        else None,
        "reward_operator": user_brief(op),
        "milestones": milestones,
        "cycle_days": milestones[-1]["days"],
        "updated_by": user_brief(updater),
        "updated_at": config.updated_at,
    }


def get_config(session: Session, merchant_id: int) -> dict:
    config = session.get(CheckinConfig, merchant_id)
    return _serialize_config(session, merchant_id, config)


def update_config(
    session: Session,
    actor: Actor,
    *,
    enabled: bool | None = None,
    start_date: str | None = None,
    reward_operator_id: int | None = None,
    update_reward_operator: bool = False,
    milestones: list[dict] | None = None,
    ip: str = "",
) -> dict:
    if not actor.is_admin:
        raise ForbiddenError("只有门店管理员可以修改频道签到活动设置")

    merchant_id = actor.merchant_id
    stamp = now_text()
    today_str = now_cn().date().isoformat()
    config = session.get(CheckinConfig, merchant_id)
    if config is None:
        default_op = _default_reward_operator(session, merchant_id)
        config = CheckinConfig(
            merchant_id=merchant_id,
            enabled=False,
            start_date=today_str,
            reward_operator_id=int(default_op.id) if default_op else actor.id,
            milestones=json.dumps(list(DEFAULT_MILESTONES), ensure_ascii=False),
            updated_by=actor.id,
            updated_at=stamp,
        )
        session.add(config)

    changes: list[str] = []
    if enabled is not None:
        config.enabled = bool(enabled)
        changes.append("开启活动" if enabled else "关闭活动")
    if start_date is not None:
        clean_start = _parse_day(start_date)
        config.start_date = clean_start
        changes.append(f"开始日期 {clean_start}")
    elif not config.start_date:
        config.start_date = today_str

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
                or not op.is_active
            ):
                raise AppError("发奖操作账号不存在或已停用")
            config.reward_operator_id = int(op.id)
            changes.append(f"发奖账号 {op.display_name or op.username}")

    if milestones is not None:
        clean_tiers = _normalize_milestones(milestones)
        config.milestones = json.dumps(clean_tiers, ensure_ascii=False)
        changes.append(
            "奖励档位 "
            + " / ".join(
                f"{t['days']}天¥{_format_yuan(t['reward_cents'])}" for t in clean_tiers
            )
        )

    config.updated_by = actor.id
    config.updated_at = stamp
    session.flush()

    write_audit(
        session,
        merchant_id=merchant_id,
        user_id=actor.id,
        action="update_checkin_config",
        target_type="checkin_config",
        target_id=merchant_id,
        detail="更新频道签到设置：" + ("；".join(changes) if changes else "无变更"),
        ip=ip,
    )
    return _serialize_config(session, merchant_id, config)


def compute_streak_timeline(
    sorted_days: list[str], cycle_days: int
) -> list[tuple[str, str, int]]:
    """按自然日升序计算每次有效打卡所属轮次起点与连续第几天。

    规则：
    - 连续（与上一打卡日相差 1 天）：若上一天已满 cycle_days（如 20 天），则次日开启新一轮从第 1 天算；否则 +1。
    - 断签（相差 >= 2 天）或首次打卡：从第 1 天重新开始新一轮。
    返回 [(day_str, cycle_start_str, streak_day), ...]。
    """
    if not sorted_days or cycle_days <= 0:
        return []
    timeline: list[tuple[str, str, int]] = []
    prev_dt: date | None = None
    cycle_start = ""
    streak = 0
    for day_str in sorted_days:
        try:
            cur_dt = date.fromisoformat(day_str)
        except ValueError:
            continue
        if prev_dt is None or (cur_dt - prev_dt).days > 1:
            streak = 1
            cycle_start = day_str
        elif (cur_dt - prev_dt).days == 1:
            if streak >= cycle_days:
                streak = 1
                cycle_start = day_str
            else:
                streak += 1
        else:
            # 同一天重复传入时跳过
            continue
        prev_dt = cur_dt
        timeline.append((day_str, cycle_start, streak))
    return timeline


def compute_current_status(
    sorted_days: list[str],
    *,
    today_str: str,
    milestones: list[dict[str, int]],
) -> dict:
    """基于有效打卡日列表计算玩家在 today_str 时的实时连续打卡状态。"""
    cycle_days = milestones[-1]["days"] if milestones else 20
    timeline = compute_streak_timeline(sorted_days, cycle_days)
    today_dt = date.fromisoformat(today_str)
    yesterday_str = (today_dt - timedelta(days=1)).isoformat()

    checked_in_today = False
    current_streak = 0
    cycle_start_date: str | None = None
    last_checkin_date: str | None = None
    cycle_completed_today = False

    if timeline:
        last_day, last_cycle_start, last_streak = timeline[-1]
        last_checkin_date = last_day
        if last_day == today_str:
            checked_in_today = True
            current_streak = last_streak
            cycle_start_date = last_cycle_start
            cycle_completed_today = last_streak >= cycle_days
        elif last_day == yesterday_str:
            checked_in_today = False
            if last_streak >= cycle_days:
                # 昨天刚好满轮，今天打卡即新一轮第 1 天
                current_streak = 0
                cycle_start_date = None
            else:
                current_streak = last_streak
                cycle_start_date = last_cycle_start

    next_milestone = None
    for tier in milestones:
        if current_streak < tier["days"]:
            next_milestone = {
                "days": tier["days"],
                "reward_cents": tier["reward_cents"],
                "remaining_days": tier["days"] - current_streak,
            }
            break

    return {
        "current_streak": current_streak,
        "cycle_days": cycle_days,
        "cycle_start_date": cycle_start_date,
        "checked_in_today": checked_in_today,
        "cycle_completed_today": cycle_completed_today,
        "last_checkin_date": last_checkin_date,
        "total_checkin_days": len(timeline),
        "next_milestone": next_milestone,
    }


def _is_checkin_ineligible(player: Player, tea_free_keys: set[str]) -> bool:
    """专属茶水玩家与免茶水名单玩家均不得参与频道签到活动。"""
    return player.custom_tea_cents is not None or base_name(player.game_id) in tea_free_keys


def _player_valid_days(
    session: Session,
    merchant_id: int,
    player_id: int,
    *,
    start_date: str,
) -> list[str]:
    """查询单个玩家在 start_date（含）之后的所有有效打卡自然日（升序去重，合并对局与手动打卡）。"""
    day_expr = func.substr(GameSession.played_at, 1, 10)
    session_days = session.scalars(
        select(day_expr)
        .join(SessionPlayer, SessionPlayer.session_id == GameSession.id)
        .where(
            GameSession.merchant_id == merchant_id,
            GameSession.voided_at.is_(None),
            SessionPlayer.player_id == player_id,
            SessionPlayer.tea_fee_cents > 0,
            day_expr >= start_date,
        )
        .distinct()
    )
    manual_days = session.scalars(
        select(CheckinManualDay.checked_on).where(
            CheckinManualDay.merchant_id == merchant_id,
            CheckinManualDay.player_id == player_id,
            CheckinManualDay.checked_on >= start_date,
        )
    )
    all_days = {str(d) for d in session_days if d} | {str(d) for d in manual_days if d}
    return sorted(all_days)


def _evaluate_player_rewards(
    session: Session,
    merchant_id: int,
    config: CheckinConfig,
    reward_actor: Actor,
    player: Player,
    *,
    trigger_session_id: int | None,
    ip: str = "",
) -> list[dict]:
    """按玩家当前全部有效打卡日（对局+手动）评估并补发未发过的连续达标奖励。"""
    enrolled_on = (player.checkin_enrolled_on or "").strip()
    if len(enrolled_on) != 10:
        return []
    milestones = _load_milestones(config.milestones)
    cycle_days = milestones[-1]["days"]
    milestone_map = {m["days"]: m["reward_cents"] for m in milestones}
    raw_pid = int(player.id)

    days = _player_valid_days(session, merchant_id, raw_pid, start_date=enrolled_on)
    timeline = compute_streak_timeline(days, cycle_days)
    granted: list[dict] = []

    for day_str, cycle_start, streak_day in timeline:
        reward_cents = milestone_map.get(streak_day)
        if reward_cents is None:
            continue
        already = session.scalar(
            select(CheckinReward.id).where(
                CheckinReward.merchant_id == merchant_id,
                CheckinReward.player_id == raw_pid,
                CheckinReward.cycle_start_date == cycle_start,
                CheckinReward.milestone_days == streak_day,
            )
        )
        if already is not None:
            continue

        yuan_text = _format_yuan(reward_cents)
        ledger_note = f"频道签到连续{streak_day}天奖励"
        dep_res = deposits.add_deposit(
            session,
            reward_actor,
            raw_pid,
            reward_cents,
            ledger_note,
            apply_campaign=False,
        )
        ledger_entry_id = int(dep_res["entry"]["id"])

        cf_reason = f"频道签到连续{streak_day}天奖励 · {player.game_id}"
        cf_res = channel_finance.create_entry(
            session,
            reward_actor,
            kind="expense",
            amount_cents=reward_cents,
            occurred_on=day_str,
            reason=cf_reason,
            handler_name=player.game_id,
            ip=ip,
        )
        channel_entry_id = int(cf_res["id"])

        reward_row = CheckinReward(
            merchant_id=merchant_id,
            player_id=raw_pid,
            cycle_start_date=cycle_start,
            milestone_days=streak_day,
            reward_cents=reward_cents,
            achieved_on=day_str,
            trigger_session_id=trigger_session_id,
            ledger_entry_id=ledger_entry_id,
            channel_entry_id=channel_entry_id,
            operator_id=reward_actor.id,
            created_at=now_text(),
        )
        session.add(reward_row)
        session.flush()

        write_audit(
            session,
            merchant_id=merchant_id,
            user_id=reward_actor.id,
            action="checkin_auto_reward",
            target_type="player",
            target_id=raw_pid,
            detail=(
                f"频道签到自动发奖：{player.game_id} 连续 {streak_day} 天"
                f"（轮次 {cycle_start}），加押金 ¥{yuan_text} 并记频道支出"
                + ("（由管理员手动打卡触发）" if trigger_session_id is None else "")
            ),
            ip=ip,
        )
        granted.append(
            {
                "player_id": raw_pid,
                "game_id": player.game_id,
                "milestone_days": streak_day,
                "reward_cents": reward_cents,
                "achieved_on": day_str,
                "cycle_start_date": cycle_start,
            }
        )

    return granted


def process_session_checkins(
    session: Session,
    actor: Actor,
    game_session: GameSession,
    *,
    ip: str = "",
) -> list[dict]:
    """在开局或恢复场次的同一事务内评估已报名玩家的连续打卡，达标则自动加押金并记频道支出。"""
    merchant_id = int(game_session.merchant_id)
    config = session.get(CheckinConfig, merchant_id)
    if config is None or not config.enabled:
        return []

    played_day = (game_session.played_at or "")[:10]
    if len(played_day) != 10:
        return []

    charged_player_ids = list(
        session.scalars(
            select(SessionPlayer.player_id).where(
                SessionPlayer.session_id == game_session.id,
                SessionPlayer.tea_fee_cents > 0,
            )
        )
    )
    if not charged_player_ids:
        return []

    reward_actor = _resolve_reward_actor(session, merchant_id, config, actor)
    tea_free_keys = tea_free_name_keys(session, merchant_id)
    granted: list[dict] = []

    for raw_pid in dict.fromkeys(int(pid) for pid in charged_player_ids):
        player = session.get(Player, raw_pid)
        if (
            player is None
            or player.deleted_at is not None
            or player.is_blacklisted
            or not player.checkin_enrolled
            or _is_checkin_ineligible(player, tea_free_keys)
        ):
            continue
        enrolled_on = (player.checkin_enrolled_on or "").strip()
        if len(enrolled_on) != 10 or played_day < enrolled_on:
            continue

        granted.extend(
            _evaluate_player_rewards(
                session,
                merchant_id,
                config,
                reward_actor,
                player,
                trigger_session_id=int(game_session.id),
                ip=ip,
            )
        )

    return granted


def manual_checkin(
    session: Session,
    actor: Actor,
    *,
    player_id: int,
    checked_on: str | None = None,
    note: str = "",
    ip: str = "",
) -> dict:
    """管理员手动为已报名玩家补记某天打卡（如换号来玩），同一事务内自动评估连续达标发奖。"""
    if not actor.is_admin:
        raise ForbiddenError("只有门店管理员可以手动打卡")

    merchant_id = int(actor.merchant_id)
    player = session.get(Player, int(player_id))
    if (
        player is None
        or int(player.merchant_id) != merchant_id
        or player.deleted_at is not None
    ):
        raise NotFoundError("找不到该玩家")
    if player.is_blacklisted:
        raise AppError("黑名单玩家无法参与签到打卡")
    if not player.checkin_enrolled:
        raise AppError("该玩家尚未加入签到活动，请先在玩家库打上「签到」标记")
    tea_free_keys = tea_free_name_keys(session, merchant_id)
    if _is_checkin_ineligible(player, tea_free_keys):
        raise AppError("专属茶水或免茶水玩家不可参与频道签到")

    today_str = now_cn().date().isoformat()
    target_day = _parse_day(checked_on) if (checked_on and checked_on.strip()) else today_str
    if target_day > today_str:
        raise AppError("不能为未来日期打卡")

    enrolled_on = (player.checkin_enrolled_on or "").strip()
    if len(enrolled_on) == 10 and target_day < enrolled_on:
        raise AppError(f"打卡日期不能早于该玩家报名日期（{enrolled_on}）")

    effective_start = enrolled_on if len(enrolled_on) == 10 else target_day
    existing_days = _player_valid_days(
        session, merchant_id, int(player.id), start_date=effective_start
    )
    if target_day in existing_days:
        raise AppError(f"「{player.game_id}」在 {target_day} 已打卡，无需重复补卡")

    clean_note = (note or "").strip()[:100]
    session.add(
        CheckinManualDay(
            merchant_id=merchant_id,
            player_id=int(player.id),
            checked_on=target_day,
            note=clean_note,
            operator_id=actor.id,
            created_at=now_text(),
        )
    )
    session.flush()

    write_audit(
        session,
        merchant_id=merchant_id,
        user_id=actor.id,
        action="checkin_manual",
        target_type="player",
        target_id=int(player.id),
        detail=(
            f"管理员手动打卡：{player.game_id} · {target_day}"
            + (f"（备注：{clean_note}）" if clean_note else "")
        ),
        ip=ip,
    )

    granted: list[dict] = []
    config = session.get(CheckinConfig, merchant_id)
    if config is not None and config.enabled:
        reward_actor = _resolve_reward_actor(session, merchant_id, config, actor)
        granted = _evaluate_player_rewards(
            session,
            merchant_id,
            config,
            reward_actor,
            player,
            trigger_session_id=None,
            ip=ip,
        )

    milestones = _load_milestones(config.milestones) if config else [dict(i) for i in DEFAULT_MILESTONES]
    updated_days = _player_valid_days(
        session, merchant_id, int(player.id), start_date=effective_start
    )
    status = compute_current_status(updated_days, today_str=today_str, milestones=milestones)
    return {
        "player_id": int(player.id),
        "game_id": player.game_id,
        "checked_on": target_day,
        "note": clean_note,
        "granted_rewards": granted,
        **status,
    }


def get_player_status(session: Session, merchant_id: int, player_id: int) -> dict:
    """玩家端查询本人的频道签到进度与历史领奖记录。"""
    config = session.get(CheckinConfig, merchant_id)
    if config is None or not config.enabled:
        return {"enabled": False}

    milestones = _load_milestones(config.milestones)
    player = session.get(Player, int(player_id))
    tea_free_keys = tea_free_name_keys(session, merchant_id)
    if player is None or _is_checkin_ineligible(player, tea_free_keys):
        return {"enabled": False}
    enrolled_on = (player.checkin_enrolled_on or "").strip()
    if not player.checkin_enrolled or len(enrolled_on) != 10:
        return {
            "enabled": True,
            "enrolled": False,
            "milestones": milestones,
            "cycle_days": milestones[-1]["days"],
        }

    today_str = now_cn().date().isoformat()
    days = _player_valid_days(session, merchant_id, player_id, start_date=enrolled_on)
    status = compute_current_status(days, today_str=today_str, milestones=milestones)

    rewards = list(
        session.scalars(
            select(CheckinReward)
            .where(
                CheckinReward.merchant_id == merchant_id,
                CheckinReward.player_id == player_id,
            )
            .order_by(desc(CheckinReward.id))
            .limit(20)
        )
    )
    return {
        "enabled": True,
        "enrolled": True,
        "enrolled_on": enrolled_on,
        "milestones": milestones,
        **status,
        "rewards": [
            {
                "id": int(r.id),
                "milestone_days": int(r.milestone_days),
                "reward_cents": int(r.reward_cents),
                "achieved_on": r.achieved_on,
                "cycle_start_date": r.cycle_start_date,
                "created_at": r.created_at,
            }
            for r in rewards
        ],
    }


def list_overview(session: Session, merchant_id: int, *, q: str = "") -> dict:
    """门店端「小工具 → 频道签到」总览：配置、可选发奖账号、已报名玩家进度榜、汇总统计与今日达标播报。"""
    config_data = get_config(session, merchant_id)
    milestones = config_data["milestones"]
    today_str = now_cn().date().isoformat()

    # 活跃门店账号列表（供管理员选择发奖账号）
    operators = list(
        session.scalars(
            select(User)
            .where(
                User.merchant_id == merchant_id,
                User.is_superadmin.is_(False),
                User.is_active.is_(True),
            )
            .order_by(desc(User.can_pay_salary), desc(User.role == "admin"), User.id.asc())
        )
    )

    # 只统计与展示已打「参与签到」标记且非专属茶水/非免茶水的在库非黑名单玩家
    enrolled_players = list(
        session.scalars(
            select(Player).where(
                Player.merchant_id == merchant_id,
                Player.deleted_at.is_(None),
                Player.is_blacklisted.is_(False),
                Player.checkin_enrolled.is_(True),
                Player.custom_tea_cents.is_(None),
            )
        )
    )
    tea_free_keys = tea_free_name_keys(session, merchant_id)
    if tea_free_keys:
        enrolled_players = [
            p for p in enrolled_players if base_name(p.game_id) not in tea_free_keys
        ]

    days_by_player: dict[int, set[str]] = {}
    if enrolled_players:
        enrolled_ids = [int(p.id) for p in enrolled_players]
        min_enrolled_on = min(
            ((p.checkin_enrolled_on or today_str) for p in enrolled_players),
            default=today_str,
        )
        day_expr = func.substr(GameSession.played_at, 1, 10)
        raw_pairs = session.execute(
            select(SessionPlayer.player_id, day_expr)
            .join(GameSession, SessionPlayer.session_id == GameSession.id)
            .where(
                GameSession.merchant_id == merchant_id,
                GameSession.voided_at.is_(None),
                SessionPlayer.player_id.in_(enrolled_ids),
                SessionPlayer.tea_fee_cents > 0,
                day_expr >= min_enrolled_on,
            )
            .distinct()
        ).all()
        for pid, day_val in raw_pairs:
            if day_val:
                days_by_player.setdefault(int(pid), set()).add(str(day_val))

        manual_pairs = session.execute(
            select(CheckinManualDay.player_id, CheckinManualDay.checked_on).where(
                CheckinManualDay.merchant_id == merchant_id,
                CheckinManualDay.player_id.in_(enrolled_ids),
                CheckinManualDay.checked_on >= min_enrolled_on,
            )
        ).all()
        for pid, day_val in manual_pairs:
            if day_val:
                days_by_player.setdefault(int(pid), set()).add(str(day_val))

    keyword = (q or "").strip().lower()
    leaderboard: list[dict] = []
    checked_in_today_count = 0
    active_streak_count = 0

    for player in enrolled_players:
        pid = int(player.id)
        enrolled_on = (player.checkin_enrolled_on or today_str).strip()
        day_list = sorted(d for d in days_by_player.get(pid, set()) if d >= enrolled_on)
        st = compute_current_status(
            day_list, today_str=today_str, milestones=milestones
        )
        if st["checked_in_today"]:
            checked_in_today_count += 1
        if st["current_streak"] > 0:
            active_streak_count += 1
        if keyword and keyword not in player.game_id.lower():
            continue
        leaderboard.append(
            {
                "player_id": pid,
                "game_id": player.game_id,
                "enrolled_on": enrolled_on,
                **st,
            }
        )

    leaderboard.sort(
        key=lambda item: (
            -item["current_streak"],
            0 if item["checked_in_today"] else 1,
            -item["total_checkin_days"],
            item["game_id"],
        )
    )

    reward_stats = session.execute(
        select(
            func.count(),
            func.coalesce(func.sum(CheckinReward.reward_cents), 0),
        ).where(CheckinReward.merchant_id == merchant_id)
    ).one()

    today_rewards = list_rewards(
        session, merchant_id, achieved_on=today_str, page=1, page_size=100
    )["items"]

    return {
        "config": config_data,
        "operators": [
            {
                "id": int(u.id),
                "username": u.username,
                "display_name": u.display_name or u.username,
                "role": u.role,
                "can_pay_salary": bool(u.can_pay_salary),
            }
            for u in operators
        ],
        "stats": {
            "enrolled_count": len(enrolled_players),
            "today_checked_in_count": checked_in_today_count,
            "active_streak_count": active_streak_count,
            "total_reward_count": int(reward_stats[0] or 0),
            "total_reward_cents": int(reward_stats[1] or 0),
        },
        "leaderboard": leaderboard,
        "today_rewards": today_rewards,
    }


def list_rewards(
    session: Session,
    merchant_id: int,
    *,
    achieved_on: str | None = None,
    page: int = 1,
    page_size: int = 30,
) -> dict:
    conds = [CheckinReward.merchant_id == merchant_id]
    if achieved_on and achieved_on.strip():
        conds.append(CheckinReward.achieved_on == _parse_day(achieved_on))
    total = int(
        session.scalar(select(func.count()).select_from(CheckinReward).where(*conds))
        or 0
    )
    if total == 0:
        return {"items": [], "total": 0, "page": page, "page_size": page_size}

    rows = list(
        session.scalars(
            select(CheckinReward)
            .where(*conds)
            .order_by(desc(CheckinReward.id))
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    pids = {int(r.player_id) for r in rows}
    uids = {int(r.operator_id) for r in rows}
    players_map = {
        int(p.id): p for p in session.scalars(select(Player).where(Player.id.in_(pids)))
    }
    users_map = {
        int(u.id): u for u in session.scalars(select(User).where(User.id.in_(uids)))
    }

    items = [
        {
            "id": int(r.id),
            "player_id": int(r.player_id),
            "game_id": players_map[int(r.player_id)].game_id
            if int(r.player_id) in players_map
            else f"#{r.player_id}",
            "cycle_start_date": r.cycle_start_date,
            "milestone_days": int(r.milestone_days),
            "reward_cents": int(r.reward_cents),
            "achieved_on": r.achieved_on,
            "trigger_session_id": int(r.trigger_session_id)
            if r.trigger_session_id is not None
            else None,
            "ledger_entry_id": int(r.ledger_entry_id)
            if r.ledger_entry_id is not None
            else None,
            "channel_entry_id": int(r.channel_entry_id)
            if r.channel_entry_id is not None
            else None,
            "operator": user_brief(users_map.get(int(r.operator_id))),
            "created_at": r.created_at,
        }
        for r in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def list_public_rewards(
    session: Session,
    merchant_name: str,
    *,
    limit: int = 30,
) -> dict:
    """供官网公开展示的签到领奖名单，仅返回脱敏后的游戏 ID、档位、金额与达成日期。"""
    from app.services.roster import _resolve_public_merchant

    merchant = _resolve_public_merchant(session, merchant_name)
    cond = CheckinReward.merchant_id == merchant.id
    total_count, total_reward_cents = session.execute(
        select(
            func.count(CheckinReward.id),
            func.coalesce(func.sum(CheckinReward.reward_cents), 0),
        ).where(cond)
    ).one()
    total_count = int(total_count or 0)
    total_reward_cents = int(total_reward_cents or 0)
    if total_count == 0:
        return {
            "merchant_name": merchant.name,
            "total_count": 0,
            "total_reward_cents": 0,
            "items": [],
        }

    rows = list(
        session.scalars(
            select(CheckinReward)
            .where(cond)
            .order_by(desc(CheckinReward.achieved_on), desc(CheckinReward.id))
            .limit(limit)
        )
    )
    pids = {int(r.player_id) for r in rows}
    game_id_map = {
        int(pid): str(gid)
        for pid, gid in session.execute(
            select(Player.id, Player.game_id).where(Player.id.in_(pids))
        ).all()
    }
    items = [
        {
            "game_id": game_id_map.get(int(r.player_id), f"#{r.player_id}"),
            "milestone_days": int(r.milestone_days),
            "reward_cents": int(r.reward_cents),
            "achieved_on": r.achieved_on,
        }
        for r in rows
    ]
    return {
        "merchant_name": merchant.name,
        "total_count": total_count,
        "total_reward_cents": total_reward_cents,
        "items": items,
    }

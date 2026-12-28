"""场次：预览扣费、开局、列表。开局只能落在本商家自己的批次里。"""

from __future__ import annotations

from datetime import date as date_cls, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.deps import Actor
from app.errors import AppError, ForbiddenError
from app.models import (
    GameSession,
    LedgerEntry,
    Player,
    SalaryPayment,
    SessionPlayer,
)
from app.serializers import session_player_row, session_row
from app.scope import scoped_get
from app.services import checkin as checkin_service
from app.services import options
from app.services.ai_matching import base_name
from app.services.audit import write_audit
from app.services.deposits import (
    _write_entry,
    apply_bonus_delta,
    apply_cash_delta,
    apply_tea_deduction,
)
from app.services.money import deposit_level, format_yuan
from app.services.players import clean_text, get_player
from app.services.tool_lists import tea_free_name_keys
from app.timeutil import (
    bound_end_text,
    bound_end_text_safe,
    bound_start_text,
    bound_start_text_safe,
    normalize_played_at,
    now_cn,
    now_text,
    parse_text,
)

MAX_PLAYERS = 10
SETTLE_TEAM_SIZE = 5
SETTLE_MAX_TEAM_SIZE = 5
SETTLE_MAX_TOTAL_PLAYERS = 10


def default_name(session: Session, played_at: str, merchant_id: int) -> str:
    moment = parse_text(played_at)
    index = int(
        session.scalar(
            select(func.count())
            .select_from(GameSession)
            .where(
                GameSession.merchant_id == merchant_id,
                GameSession.skip_tea.is_(False),
                GameSession.played_at.startswith(moment.date().isoformat()),
            )
        )
        or 0
    )
    return f"{moment.month}月{moment.day}日 第{index + 1}局"


def default_settle_only_name(session: Session, played_at: str, merchant_id: int) -> str:
    moment = parse_text(played_at)
    index = int(
        session.scalar(
            select(func.count())
            .select_from(GameSession)
            .where(
                GameSession.merchant_id == merchant_id,
                GameSession.skip_tea.is_(True),
                GameSession.played_at.startswith(moment.date().isoformat()),
            )
        )
        or 0
    )
    return f"{moment.month}月{moment.day}日 纯清包#{index + 1}"


def _unique_ids(player_ids: list[int]) -> list[int]:
    seen: set[int] = set()
    result: list[int] = []
    for raw in player_ids:
        try:
            value = int(raw)
        except (TypeError, ValueError) as exc:
            raise AppError("玩家参数不正确") from exc
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _effective_tea_cents(player: Player, default_tea_cents: int) -> tuple[int, bool]:
    """返回该玩家本局实际茶水及是否使用了专属茶水（已设专属价则优先覆盖本局默认）。"""
    if player.custom_tea_cents is not None:
        return int(player.custom_tea_cents), True
    return int(default_tea_cents), False


def preview_session(
    session: Session, merchant_id: int, player_ids: list[int], tea_fee_cents: int
) -> dict:
    if tea_fee_cents < 0:
        raise AppError("茶水不能为负")
    ids = _unique_ids(player_ids)
    if len(ids) > MAX_PLAYERS:
        raise AppError(f"一局最多 {MAX_PLAYERS} 个人")
    low, high = options.thresholds(session, merchant_id)
    tea_free = tea_free_name_keys(session, merchant_id)

    items: list[dict] = []
    removed: list[str] = []
    for player_id in ids:
        player = get_player(session, player_id, merchant_id)
        if base_name(player.game_id) in tea_free:
            removed.append(player.game_id)
            continue
        player_tea, is_custom = _effective_tea_cents(player, tea_fee_cents)
        before = int(player.deposit_cents) + int(player.bonus_cents)
        bonus_before = int(player.bonus_cents)
        bonus_used = min(bonus_before, player_tea)
        cash_after = int(player.deposit_cents) - (player_tea - bonus_used)
        bonus_after = bonus_before - bonus_used
        after = cash_after + bonus_after
        items.append(
            {
                "player_id": player.id,
                "game_id": player.game_id,
                "account": player.account,
                "before_cents": before,
                "deduct_cents": player_tea,
                "custom_tea": is_custom,
                "after_cents": after,
                "deposit_before_cents": int(player.deposit_cents),
                "deposit_after_cents": cash_after,
                "bonus_before_cents": bonus_before,
                "bonus_after_cents": bonus_after,
                "bonus_deduct_cents": bonus_used,
                "level": deposit_level(after, low, high),
                "negative": after < 0,
            }
        )
    negative = [item for item in items if item["negative"]]
    return {
        "items": items,
        "count": len(items),
        "tea_fee_cents": int(tea_fee_cents),
        "tea_total_cents": sum(int(item["deduct_cents"]) for item in items),
        "negative_count": len(negative),
        "negative_players": [item["game_id"] for item in negative],
        "tea_free_removed": removed,
    }


def open_session(
    session: Session,
    actor: Actor,
    *,
    name: str = "",
    played_at: str | None = None,
    note: str = "",
    tea_fee_cents: int = 0,
    player_ids: list[int] | None = None,
    ip: str = "",
) -> dict:
    if tea_fee_cents < 0:
        raise AppError("茶水不能为负")
    ids = _unique_ids(player_ids or [])
    if not ids:
        raise AppError("请选择玩家")
    if len(ids) > MAX_PLAYERS:
        raise AppError(f"一局最多 {MAX_PLAYERS} 个人")

    merchant_id = actor.merchant_id

    try:
        moment = normalize_played_at(played_at)
    except ValueError as exc:
        raise AppError("场次时间格式不正确") from exc

    players = [get_player(session, player_id, merchant_id) for player_id in ids]
    blocked = [player.game_id for player in players if player.is_blacklisted]
    if blocked:
        raise AppError("黑名单玩家不能开局：" + "、".join(blocked))

    tea_free = tea_free_name_keys(session, merchant_id)
    kept: list[Player] = []
    removed: list[str] = []
    for player in players:
        if base_name(player.game_id) in tea_free:
            removed.append(player.game_id)
        else:
            kept.append(player)
    if not kept:
        raise AppError("选中的玩家都在免茶水名单里，不能开局")
    players = kept

    title = clean_text(name, "场次名称", 64) or default_name(session, moment, merchant_id)
    note_text = clean_text(note, "备注", 200)
    stamp = now_text()

    game = GameSession(
        merchant_id=merchant_id,
        name=title,
        played_at=moment,
        tea_fee_cents=int(tea_fee_cents),
        note=note_text,
        operator_id=actor.id,
        player_count=len(players),
        created_at=stamp,
    )
    session.add(game)
    session.flush()
    game_id = game.id

    members: list[SessionPlayer] = []
    tea_total_cents = 0
    for player in players:
        player_id = player.id
        player_tea, _ = _effective_tea_cents(player, tea_fee_cents)
        tea_total_cents += player_tea
        (
            cash_before,
            cash_after,
            bonus_before,
            bonus_after,
            bonus_used,
        ) = apply_tea_deduction(
            session,
            player_id,
            player_tea,
            merchant_id=merchant_id,
        )
        entry = _write_entry(
            session,
            actor=actor,
            player_id=player_id,
            reason="normal_deduct",
            amount_cents=player_tea,
            deposit_before=cash_before,
            deposit_after=cash_after,
            bonus_before=bonus_before,
            bonus_after=bonus_after,
            bonus_amount_cents=bonus_used,
            batch_id=None,
            session_id=game_id,
            note=note_text,
        )
        member = SessionPlayer(
            session_id=game_id,
            player_id=player_id,
            tea_fee_cents=player_tea,
            balance_before_cents=cash_before + bonus_before,
            balance_after_cents=cash_after + bonus_after,
            ledger_id=entry.id,
        )
        session.add(member)
        members.append(member)

    # 单局茶水仅作用于本局，不覆盖全店默认 last_tea_cents
    session.flush()

    write_audit(
        session,
        merchant_id=merchant_id,
        user_id=actor.id,
        action="open_session",
        target_type="session",
        target_id=game_id,
        detail=f"开局 {title}，{len(players)} 人，茶水合计 {tea_total_cents} 分",
        ip=ip,
    )

    refreshed = get_session_model(session, game_id, merchant_id)
    checkin_rewards = checkin_service.process_session_checkins(
        session, actor, refreshed, ip=ip
    )
    data = session_row(refreshed, members)
    data["tea_free_removed"] = removed
    data["voidable"] = True
    data["void_block_reason"] = None
    data["restorable"] = False
    data["checkin_rewards"] = checkin_rewards
    return data


def _yuan_compact(cents: int) -> str:
    text = format_yuan(cents)
    return text[:-3] if text.endswith(".00") else text


def _validate_settle_sides(
    session: Session,
    merchant_id: int,
    winner_ids: list[int],
    loser_ids: list[int],
    tea_only_ids: list[int] | None = None,
    *,
    skip_tea: bool = False,
    settle_stake_cents: int | None = None,
    tea_fee_cents: int | None = None,
) -> tuple[int, int, list[Player], list[Player], list[Player]]:
    if not options.settle_mode_enabled(session, merchant_id):
        raise AppError("本店尚未开启记账清包模式，请先在设置中启用")
    if settle_stake_cents is None:
        stake_cents = options.settle_stake_cents(session, merchant_id)
    else:
        stake_cents = int(settle_stake_cents)
        if stake_cents <= 0:
            raise AppError("单局本金必须大于 0")
    if skip_tea:
        resolved_tea_cents = 0
    elif tea_fee_cents is None:
        resolved_tea_cents = options.last_tea_cents(session, merchant_id)
    else:
        resolved_tea_cents = int(tea_fee_cents)
        if resolved_tea_cents < 0:
            raise AppError("茶水不能为负数")

    raw_tea_only = list(tea_only_ids or [])
    w_ids = _unique_ids(winner_ids)
    l_ids = _unique_ids(loser_ids)
    t_ids = _unique_ids(raw_tea_only)
    if (
        len(w_ids) != len(winner_ids)
        or len(l_ids) != len(loser_ids)
        or len(t_ids) != len(raw_tea_only)
    ):
        raise AppError("同一组内不能重复选择同一位玩家")
    w_set, l_set, t_set = set(w_ids), set(l_ids), set(t_ids)
    if (w_set & l_set) or (w_set & t_set) or (l_set & t_set):
        raise AppError("同一位玩家不能重复出现在多个阵营或发包名单中")
    if skip_tea and t_ids:
        raise AppError("纯清包（不扣茶水）模式下无需加入「发包·只扣茶水」玩家，直接移出即可")
    if len(w_ids) < 1 or len(l_ids) < 1:
        raise AppError("清包局至少需要 1 名胜方和 1 名败方")
    if len(w_ids) != len(l_ids):
        raise AppError("清包局胜方和败方人数必须相等（1V1 ~ 5V5）")
    if len(w_ids) > SETTLE_MAX_TEAM_SIZE:
        raise AppError(f"清包局每侧最多 {SETTLE_MAX_TEAM_SIZE} 名玩家")
    if not skip_tea and len(w_ids) + len(l_ids) + len(t_ids) != SETTLE_MAX_TOTAL_PLAYERS:
        raise AppError(
            f"清包局总人数必须恰好为 {SETTLE_MAX_TOTAL_PLAYERS} 人（含发包·只扣茶水玩家）"
        )

    winners = [get_player(session, pid, merchant_id) for pid in w_ids]
    losers = [get_player(session, pid, merchant_id) for pid in l_ids]
    tea_only = [get_player(session, pid, merchant_id) for pid in t_ids]
    blocked = [p.game_id for p in (*winners, *losers, *tea_only) if p.is_blacklisted]
    if blocked:
        raise AppError("黑名单玩家不能参与清包：" + "、".join(blocked))
    return stake_cents, resolved_tea_cents, winners, losers, tea_only


def _recent_duplicate_settle(
    session: Session,
    merchant_id: int,
    winner_ids: list[int],
    loser_ids: list[int],
    tea_only_ids: list[int] | None = None,
    *,
    skip_tea: bool = False,
) -> str | None:
    cutoff = (now_cn() - timedelta(seconds=120)).isoformat(timespec="seconds")
    recent_games = list(
        session.scalars(
            select(GameSession)
            .where(
                GameSession.merchant_id == merchant_id,
                GameSession.mode == "settle",
                GameSession.skip_tea.is_(bool(skip_tea)),
                GameSession.voided_at.is_(None),
                GameSession.created_at >= cutoff,
            )
            .order_by(GameSession.id.desc())
            .limit(5)
        )
    )
    if not recent_games:
        return None
    w_set = {int(x) for x in winner_ids}
    l_set = {int(x) for x in loser_ids}
    t_set = {int(x) for x in (tea_only_ids or [])}
    for g in recent_games:
        rows = list(
            session.scalars(
                select(SessionPlayer).where(SessionPlayer.session_id == int(g.id))
            )
        )
        g_w = {int(r.player_id) for r in rows if r.side == "win"}
        g_l = {int(r.player_id) for r in rows if r.side == "loss"}
        g_t = {int(r.player_id) for r in rows if not r.side}
        if g_w == w_set and g_l == l_set and g_t == t_set:
            return g.name or f"#{g.id}"
    return None


def _existing_external_game_session(
    session: Session,
    merchant_id: int,
    external_game_id: str | None,
) -> str | None:
    clean_gid = (external_game_id or "").strip()
    if not clean_gid:
        return None
    row = session.scalars(
        select(GameSession)
        .where(
            GameSession.merchant_id == merchant_id,
            GameSession.external_game_id == clean_gid,
            GameSession.voided_at.is_(None),
        )
        .order_by(GameSession.id.desc())
        .limit(1)
    ).first()
    if row is None:
        return None
    return row.name or f"#{row.id}"


def preview_settle_session(
    session: Session,
    merchant_id: int,
    winner_ids: list[int],
    loser_ids: list[int],
    tea_only_ids: list[int] | None = None,
    *,
    skip_tea: bool = False,
    external_game_id: str | None = None,
    settle_stake_cents: int | None = None,
    tea_fee_cents: int | None = None,
) -> dict:
    stake_cents, tea_fee_cents, winners, losers, tea_only = _validate_settle_sides(
        session,
        merchant_id,
        winner_ids,
        loser_ids,
        tea_only_ids,
        skip_tea=skip_tea,
        settle_stake_cents=settle_stake_cents,
        tea_fee_cents=tea_fee_cents,
    )
    low, high = options.thresholds(session, merchant_id)
    tea_free = tea_free_name_keys(session, merchant_id)

    def build_item(player: Player, side: str) -> dict:
        if skip_tea:
            is_exempt, player_tea, is_custom = False, 0, False
        else:
            is_exempt = base_name(player.game_id) in tea_free
            if is_exempt:
                player_tea, is_custom = 0, False
            else:
                player_tea, is_custom = _effective_tea_cents(player, tea_fee_cents)
        deposit_before = int(player.deposit_cents)
        bonus_before = int(player.bonus_cents)
        before_total = deposit_before + bonus_before
        bonus_used = min(bonus_before, player_tea)
        tea_cash = player_tea - bonus_used
        if side == "win":
            settle_delta = stake_cents
        elif side == "loss":
            settle_delta = -stake_cents
        else:
            settle_delta = 0
        deposit_after = deposit_before - tea_cash + settle_delta
        bonus_after = bonus_before - bonus_used
        after_total = deposit_after + bonus_after
        net_cents = after_total - before_total
        return {
            "player_id": int(player.id),
            "game_id": player.game_id,
            "account": player.account,
            "side": side,
            "tea_fee_cents": player_tea,
            "custom_tea": is_custom,
            "tea_free": is_exempt,
            "settle_cents": settle_delta,
            "net_cents": net_cents,
            "bonus_deduct_cents": bonus_used,
            "before_cents": before_total,
            "after_cents": after_total,
            "deposit_before_cents": deposit_before,
            "deposit_after_cents": deposit_after,
            "bonus_before_cents": bonus_before,
            "bonus_after_cents": bonus_after,
            "level": deposit_level(after_total, low, high),
            "negative": after_total < 0,
        }

    winner_items = [build_item(p, "win") for p in winners]
    loser_items = [build_item(p, "loss") for p in losers]
    tea_only_items = [build_item(p, "tea_only") for p in tea_only]
    all_items = [*winner_items, *loser_items, *tea_only_items]
    negative = [item for item in all_items if item["negative"]]
    dup_name = _recent_duplicate_settle(
        session, merchant_id, winner_ids, loser_ids, tea_only_ids, skip_tea=skip_tea
    )
    ext_dup_name = _existing_external_game_session(
        session, merchant_id, external_game_id
    )
    return {
        "stake_cents": stake_cents,
        "tea_fee_cents": tea_fee_cents,
        "skip_tea": bool(skip_tea),
        "winners": winner_items,
        "losers": loser_items,
        "tea_only": tea_only_items,
        "tea_total_cents": sum(int(i["tea_fee_cents"]) for i in all_items),
        "bonus_deduct_total_cents": sum(int(i["bonus_deduct_cents"]) for i in all_items),
        "negative_count": len(negative),
        "negative_players": [item["game_id"] for item in negative],
        "recent_duplicate": dup_name is not None,
        "duplicate_session_name": dup_name,
        "external_game_duplicate": ext_dup_name is not None,
        "external_game_duplicate_name": ext_dup_name,
    }


def _settle_note(
    side: str,
    stake_cents: int,
    player_tea: int,
    is_exempt: bool,
    extra_note: str,
    *,
    skip_tea: bool = False,
) -> str:
    if skip_tea:
        sign_side = "胜+" if side == "win" else "负-"
        prefix = "纯清包·胜" if side == "win" else "纯清包·负"
        summary = f"{prefix}（{sign_side}{_yuan_compact(stake_cents)}，不扣茶水）"
    else:
        tea_desc = "免茶水" if is_exempt else f"茶水-{_yuan_compact(player_tea)}"
        if side in ("", "tea_only"):
            summary = f"清包·发包（{tea_desc}，不清包）"
        else:
            sign_side = "胜+" if side == "win" else "负-"
            net_cents = (stake_cents if side == "win" else -stake_cents) - player_tea
            net_prefix = "+" if net_cents >= 0 else "-"
            prefix = "清包·胜" if side == "win" else "清包·负"
            summary = (
                f"{prefix}（{sign_side}{_yuan_compact(stake_cents)}，"
                f"{tea_desc}，净{net_prefix}{_yuan_compact(abs(net_cents))}）"
            )
    if extra_note:
        return f"{summary} {extra_note}"[:200]
    return summary[:200]


def create_settle_session(
    session: Session,
    actor: Actor,
    *,
    winner_ids: list[int],
    loser_ids: list[int],
    tea_only_ids: list[int] | None = None,
    skip_tea: bool = False,
    external_game_id: str | None = None,
    settle_stake_cents: int | None = None,
    tea_fee_cents: int | None = None,
    name: str = "",
    played_at: str | None = None,
    note: str = "",
    ip: str = "",
) -> dict:
    """记账清包模式结算：默认扣茶水并计局数；skip_tea=True 时仅划转 ±stake，全员 0 茶水且不增加局数/看板场次/分红。"""
    merchant_id = actor.merchant_id
    stake_cents, tea_fee_cents, winners, losers, tea_only = _validate_settle_sides(
        session,
        merchant_id,
        winner_ids,
        loser_ids,
        tea_only_ids,
        skip_tea=skip_tea,
        settle_stake_cents=settle_stake_cents,
        tea_fee_cents=tea_fee_cents,
    )
    try:
        moment = normalize_played_at(played_at)
    except ValueError as exc:
        raise AppError("场次时间格式不正确") from exc

    tea_free = tea_free_name_keys(session, merchant_id)
    plan_rows: list[tuple[int, int, str, int, bool]] = []
    for side, group in (("win", winners), ("loss", losers), ("", tea_only)):
        for player in group:
            if skip_tea:
                is_exempt, player_tea = False, 0
            else:
                is_exempt = base_name(player.game_id) in tea_free
                if is_exempt:
                    player_tea = 0
                else:
                    player_tea, _ = _effective_tea_cents(player, tea_fee_cents)
            if side == "win":
                settle_delta = stake_cents
            elif side == "loss":
                settle_delta = -stake_cents
            else:
                settle_delta = 0
            plan_rows.append((int(player.id), player_tea, side, settle_delta, is_exempt))

    default_title = (
        default_settle_only_name(session, moment, merchant_id)
        if skip_tea
        else default_name(session, moment, merchant_id)
    )
    title = clean_text(name, "场次名称", 64) or default_title
    note_text = clean_text(note, "备注", 200)
    clean_ext_gid = (external_game_id or "").strip()[:64] or None
    stamp = now_text()

    game = GameSession(
        merchant_id=merchant_id,
        name=title,
        played_at=moment,
        tea_fee_cents=0 if skip_tea else int(tea_fee_cents),
        mode="settle",
        settle_stake_cents=int(stake_cents),
        skip_tea=bool(skip_tea),
        external_game_id=clean_ext_gid,
        note=note_text,
        operator_id=actor.id,
        player_count=len(plan_rows),
        created_at=stamp,
    )
    session.add(game)
    session.flush()
    game_id = int(game.id)

    tea_total_cents = 0
    for player_id, player_tea, side, settle_delta, is_exempt in plan_rows:
        tea_total_cents += player_tea
        entry_desc = _settle_note(
            side, stake_cents, player_tea, is_exempt, note_text, skip_tea=skip_tea
        )
        tea_entry_id: int | None = None
        if not skip_tea:
            (
                cash_before,
                cash_after,
                bonus_before,
                bonus_after,
                bonus_used,
            ) = apply_tea_deduction(
                session, player_id, player_tea, merchant_id=merchant_id
            )
            total_before = cash_before + bonus_before
            tea_entry = _write_entry(
                session,
                actor=actor,
                player_id=player_id,
                reason="normal_deduct",
                amount_cents=player_tea,
                deposit_before=cash_before,
                deposit_after=cash_after,
                bonus_before=bonus_before,
                bonus_after=bonus_after,
                bonus_amount_cents=bonus_used,
                batch_id=None,
                session_id=game_id,
                note=entry_desc,
            )
            tea_entry_id = int(tea_entry.id)
        else:
            p_cur = get_player(session, player_id, merchant_id)
            cash_after = int(p_cur.deposit_cents)
            bonus_after = int(p_cur.bonus_cents)
            total_before = cash_after + bonus_after

        settle_ledger_id: int | None = None
        if settle_delta != 0:
            s_cash_before, s_cash_after, s_bonus_before, s_bonus_after = apply_cash_delta(
                session, player_id, settle_delta, merchant_id=merchant_id, games_delta=0
            )
            settle_reason = "settle_win" if settle_delta > 0 else "settle_loss"
            settle_entry = _write_entry(
                session,
                actor=actor,
                player_id=player_id,
                reason=settle_reason,
                amount_cents=abs(settle_delta),
                deposit_before=s_cash_before,
                deposit_after=s_cash_after,
                bonus_before=s_bonus_before,
                bonus_after=s_bonus_after,
                bonus_amount_cents=0,
                batch_id=None,
                session_id=game_id,
                note=entry_desc,
            )
            settle_ledger_id = int(settle_entry.id)
            total_after = s_cash_after + s_bonus_after
        else:
            total_after = cash_after + bonus_after

        session.add(
            SessionPlayer(
                session_id=game_id,
                player_id=player_id,
                tea_fee_cents=player_tea,
                balance_before_cents=total_before,
                balance_after_cents=total_after,
                ledger_id=tea_entry_id,
                side=side,
                settle_cents=settle_delta,
                settle_ledger_id=settle_ledger_id,
            )
        )

    session.flush()
    scale_desc = f"{len(winners)}V{len(losers)}"
    if tea_only:
        scale_desc += f" + {len(tea_only)}发包"
    if skip_tea:
        audit_detail = f"纯清包（不扣茶水） {title}，{scale_desc}（单局 ¥{_yuan_compact(stake_cents)}）"
    else:
        audit_detail = (
            f"记账清包 {title}，{scale_desc}（单局 ¥{_yuan_compact(stake_cents)}），"
            f"茶水合计 {tea_total_cents} 分"
        )
    write_audit(
        session,
        merchant_id=merchant_id,
        user_id=actor.id,
        action="open_settle_session",
        target_type="session",
        target_id=game_id,
        detail=audit_detail,
        ip=ip,
    )

    refreshed = get_session_model(session, game_id, merchant_id)
    members = list(
        session.scalars(select(SessionPlayer).where(SessionPlayer.session_id == game_id))
    )
    checkin_rewards = (
        []
        if skip_tea
        else checkin_service.process_session_checkins(session, actor, refreshed, ip=ip)
    )
    data = session_row(refreshed, members)
    data["voidable"] = True
    data["void_block_reason"] = None
    data["restorable"] = False
    data["checkin_rewards"] = checkin_rewards
    return data


def _live_salary_windows(
    session: Session, merchant_id: int, operator_ids: set[int]
) -> dict[int, list[tuple[str, str]]]:
    """查询指定操作人所有未撤销发薪记录的统计区间（归一化到秒前缀，便于闭区间比较）。"""
    if not operator_ids:
        return {}
    windows: dict[int, list[tuple[str, str]]] = {}
    rows = session.execute(
        select(
            SalaryPayment.user_id,
            SalaryPayment.period_start,
            SalaryPayment.period_end,
        ).where(
            SalaryPayment.merchant_id == merchant_id,
            SalaryPayment.voided_at.is_(None),
            SalaryPayment.user_id.in_(operator_ids),
        )
    ).all()
    for user_id, period_start, period_end in rows:
        start = bound_start_text_safe(period_start)
        end = bound_end_text_safe(period_end)
        if start and end:
            windows.setdefault(int(user_id), []).append((start[:19], end[:19]))
    return windows


def _in_salary_window(played_at: str, windows: list[tuple[str, str]]) -> bool:
    key = (played_at or "")[:19]
    if not key:
        return False
    return any(start <= key <= end for start, end in windows)


def void_session(
    session: Session,
    actor: Actor,
    session_id: int,
    *,
    note: str = "",
    ip: str = "",
) -> dict:
    """撤回未发薪的一局：软标记场次已撤回，并写正向 session_void 流水把押金/赠金原路退回、局数 -1。

    不删除任何历史流水，余额链与对账恒等式始终成立，且不计入操作人现金差额。
    护栏：
    - 只有开局本人或门店管理员可操作；
    - 不能重复撤回；
    - 场次时间落在操作人未撤销发薪区间内的，禁止撤回；
    - 参与玩家已被软删除的，禁止撤回。
    """
    merchant_id = actor.merchant_id
    game = get_session_model(session, session_id, merchant_id)
    game_id = int(game.id)
    game_name = game.name or str(game_id)
    game_operator_id = int(game.operator_id)
    game_played_at = game.played_at
    is_skip_tea = bool(game.skip_tea)

    if not (actor.is_admin or game_operator_id == int(actor.id)):
        raise ForbiddenError("只有开局本人或管理员能撤回这一局")

    if game.voided_at is not None:
        raise AppError("这一局已经撤回过了")

    if not is_skip_tea:
        salary_windows = _live_salary_windows(session, merchant_id, {game_operator_id})
        if _in_salary_window(game_played_at, salary_windows.get(game_operator_id, [])):
            raise AppError("这一局所在时段已发工资，不能撤回；如需撤回请先在「发薪记录」撤销对应批次。")

    members = list(
        session.scalars(
            select(SessionPlayer).where(SessionPlayer.session_id == game_id)
        )
    )
    member_count = len(members)

    deleted_names: list[str] = []
    reversals: list[tuple[int, int | None, int, int, int | None, int]] = []
    for member in members:
        player = session.get(Player, int(member.player_id))
        if player is None or int(player.merchant_id) != merchant_id or player.deleted_at is not None:
            deleted_names.append(player.game_id if player else f"#{member.player_id}")
            continue
        orig_entry_id: int | None = None
        cash_used = 0
        bonus_used = 0
        if not is_skip_tea:
            entry = (
                session.get(LedgerEntry, int(member.ledger_id)) if member.ledger_id else None
            )
            if entry is None or int(entry.session_id or 0) != game_id:
                raise AppError("找不到这一局的扣费流水，无法撤回")
            amount_cents = int(entry.amount_cents)
            bonus_used = int(entry.bonus_amount_cents)
            cash_used = amount_cents - bonus_used
            orig_entry_id = int(entry.id)
        settle_cents = int(member.settle_cents or 0)
        settle_entry_id: int | None = None
        if settle_cents != 0:
            s_entry = (
                session.get(LedgerEntry, int(member.settle_ledger_id))
                if member.settle_ledger_id
                else None
            )
            if s_entry is None or int(s_entry.session_id or 0) != game_id:
                raise AppError("找不到这一局的清包结算流水，无法撤回")
            settle_entry_id = int(s_entry.id)
        reversals.append(
            (
                int(member.player_id),
                orig_entry_id,
                cash_used,
                bonus_used,
                settle_entry_id,
                settle_cents,
            )
        )

    if deleted_names:
        raise AppError(
            "玩家 " + "、".join(sorted(set(deleted_names))) + " 已被删除，无法撤回这一局"
        )

    clean_note = clean_text(note, "备注", 200)
    entry_note = f"撤回 {game_name}：{clean_note}" if clean_note else f"撤回 {game_name}"
    entry_note = entry_note[:200]
    stamp = now_text()

    for (
        player_id,
        orig_entry_id,
        cash_used,
        bonus_used,
        orig_settle_id,
        settle_cents,
    ) in reversals:
        if not is_skip_tea:
            cash_before, cash_after, bonus_before, bonus_after = apply_cash_delta(
                session, player_id, cash_used, merchant_id=merchant_id, games_delta=-1
            )
            if bonus_used:
                _, cash_after, _, bonus_after = apply_bonus_delta(
                    session, player_id, bonus_used, merchant_id=merchant_id
                )
            amount_cents = cash_used + bonus_used
            before_total = cash_before + bonus_before
            after_total = cash_after + bonus_after
            session.add(
                LedgerEntry(
                    merchant_id=merchant_id,
                    player_id=player_id,
                    batch_id=None,
                    session_id=game_id,
                    reason="session_void",
                    amount_cents=amount_cents,
                    balance_before_cents=before_total,
                    balance_after_cents=after_total,
                    bonus_amount_cents=bonus_used,
                    deposit_after_cents=cash_after,
                    bonus_after_cents=bonus_after,
                    reverses_ledger_id=orig_entry_id,
                    counterparty_player_id=None,
                    transfer_group_id=None,
                    operator_id=actor.id,
                    note=entry_note,
                    created_at=stamp,
                )
            )
        if settle_cents != 0:
            reverse_delta = -settle_cents
            s_cash_before, s_cash_after, s_bonus_before, s_bonus_after = apply_cash_delta(
                session, player_id, reverse_delta, merchant_id=merchant_id, games_delta=0
            )
            void_reason = "settle_void_out" if settle_cents > 0 else "settle_void_in"
            side_desc = (
                f"扣回胜方+{_yuan_compact(settle_cents)}"
                if settle_cents > 0
                else f"退回败方-{_yuan_compact(abs(settle_cents))}"
            )
            s_note = f"{entry_note}（{side_desc}）"[:200]
            session.add(
                LedgerEntry(
                    merchant_id=merchant_id,
                    player_id=player_id,
                    batch_id=None,
                    session_id=game_id,
                    reason=void_reason,
                    amount_cents=abs(settle_cents),
                    balance_before_cents=s_cash_before + s_bonus_before,
                    balance_after_cents=s_cash_after + s_bonus_after,
                    bonus_amount_cents=0,
                    deposit_after_cents=s_cash_after,
                    bonus_after_cents=s_bonus_after,
                    reverses_ledger_id=orig_settle_id,
                    counterparty_player_id=None,
                    transfer_group_id=None,
                    operator_id=actor.id,
                    note=s_note,
                    created_at=stamp,
                )
            )

    # apply_cash_delta / apply_bonus_delta 会调用 expire_all()，重新加载后再标软撤回
    game = get_session_model(session, game_id, merchant_id)
    game.voided_at = stamp
    game.voided_by = actor.id
    game.void_note = clean_note
    session.flush()

    detail = (
        f"撤回纯清包 {game_name}，红冲 {member_count} 人输赢"
        if is_skip_tea
        else f"撤回场次 {game_name}，退回 {member_count} 人押金"
    )
    if clean_note:
        detail = f"{detail}（{clean_note}）"
    write_audit(
        session,
        merchant_id=merchant_id,
        user_id=actor.id,
        action="void_session",
        target_type="session",
        target_id=game_id,
        detail=detail[:200],
        ip=ip,
    )
    return {
        "voided": True,
        "session_id": game_id,
        "restored_player_count": member_count,
        "voided_at": stamp,
        "void_note": clean_note,
    }


def restore_session(
    session: Session,
    actor: Actor,
    session_id: int,
    *,
    note: str = "",
    ip: str = "",
) -> dict:
    """管理员恢复误撤回的场次：清除软撤回标记，并按原茶水为每位参与者重扣茶水（新写 normal_deduct 流水）、局数 +1。

    不删除或修改任何历史流水，保留原场次操作人与开局时间，对账恒等式始终成立。
    护栏（与撤回对称）：
    - 仅门店管理员可操作；
    - 场次必须处于已撤回状态；
    - 场次时间不能落入原操作人未撤销的发薪区间；
    - 参与玩家均未被软删除。
    """
    if not actor.is_admin:
        raise ForbiddenError("只有管理员能恢复已撤回的场次")

    merchant_id = actor.merchant_id
    game = get_session_model(session, session_id, merchant_id)
    game_id = int(game.id)
    game_name = game.name or str(game_id)
    game_operator_id = int(game.operator_id)
    game_played_at = game.played_at
    is_skip_tea = bool(game.skip_tea)

    if game.voided_at is None:
        raise AppError("这一局未被撤回，无需恢复")

    if not is_skip_tea:
        salary_windows = _live_salary_windows(session, merchant_id, {game_operator_id})
        if _in_salary_window(game_played_at, salary_windows.get(game_operator_id, [])):
            raise AppError(
                "这一局所在时段已发工资，不能恢复；如需恢复请先在「发薪记录」撤销对应批次。"
            )

    members = list(
        session.scalars(
            select(SessionPlayer).where(SessionPlayer.session_id == game_id)
        )
    )
    if not members:
        raise AppError("这一局没有参与玩家记录，无法恢复")

    deleted_names: list[str] = []
    targets: list[tuple[int, int, int, int | None, int, int | None]] = []
    for member in members:
        player = session.get(Player, int(member.player_id))
        if (
            player is None
            or int(player.merchant_id) != merchant_id
            or player.deleted_at is not None
        ):
            deleted_names.append(player.game_id if player else f"#{member.player_id}")
            continue
        last_void_id: int | None = None
        if not is_skip_tea:
            last_void_id = session.scalar(
                select(LedgerEntry.id)
                .where(
                    LedgerEntry.merchant_id == merchant_id,
                    LedgerEntry.session_id == game_id,
                    LedgerEntry.player_id == int(member.player_id),
                    LedgerEntry.reason == "session_void",
                )
                .order_by(LedgerEntry.id.desc())
                .limit(1)
            )
        settle_cents = int(member.settle_cents or 0)
        last_settle_void_id: int | None = None
        if settle_cents != 0:
            last_settle_void_id = session.scalar(
                select(LedgerEntry.id)
                .where(
                    LedgerEntry.merchant_id == merchant_id,
                    LedgerEntry.session_id == game_id,
                    LedgerEntry.player_id == int(member.player_id),
                    LedgerEntry.reason.in_(("settle_void_in", "settle_void_out")),
                )
                .order_by(LedgerEntry.id.desc())
                .limit(1)
            )
        targets.append(
            (
                int(member.id),
                int(member.player_id),
                0 if is_skip_tea else int(member.tea_fee_cents),
                int(last_void_id) if last_void_id is not None else None,
                settle_cents,
                int(last_settle_void_id) if last_settle_void_id is not None else None,
            )
        )

    if deleted_names:
        raise AppError(
            "玩家 " + "、".join(sorted(set(deleted_names))) + " 已被删除，无法恢复这一局"
        )

    clean_note = clean_text(note, "备注", 200)
    entry_note = (
        f"恢复误撤回 {game_name}：{clean_note}"
        if clean_note
        else f"恢复误撤回 {game_name}"
    )[:200]

    for (
        member_id,
        player_id,
        tea_fee_cents,
        last_void_id,
        settle_cents,
        last_settle_void_id,
    ) in targets:
        new_tea_ledger_id: int | None = None
        if not is_skip_tea:
            (
                cash_before,
                cash_after,
                bonus_before,
                bonus_after,
                bonus_used,
            ) = apply_tea_deduction(
                session,
                player_id,
                tea_fee_cents,
                merchant_id=merchant_id,
            )
            entry = _write_entry(
                session,
                actor=actor,
                player_id=player_id,
                reason="normal_deduct",
                amount_cents=tea_fee_cents,
                deposit_before=cash_before,
                deposit_after=cash_after,
                bonus_before=bonus_before,
                bonus_after=bonus_after,
                bonus_amount_cents=bonus_used,
                batch_id=None,
                session_id=game_id,
                reverses_ledger_id=last_void_id,
                note=entry_note,
            )
            new_tea_ledger_id = int(entry.id)
        new_settle_ledger_id: int | None = None
        if settle_cents != 0:
            s_cash_before, s_cash_after, s_bonus_before, s_bonus_after = apply_cash_delta(
                session, player_id, settle_cents, merchant_id=merchant_id, games_delta=0
            )
            s_reason = "settle_win" if settle_cents > 0 else "settle_loss"
            side_desc = (
                f"胜方+{_yuan_compact(settle_cents)}"
                if settle_cents > 0
                else f"败方-{_yuan_compact(abs(settle_cents))}"
            )
            s_entry = _write_entry(
                session,
                actor=actor,
                player_id=player_id,
                reason=s_reason,
                amount_cents=abs(settle_cents),
                deposit_before=s_cash_before,
                deposit_after=s_cash_after,
                bonus_before=s_bonus_before,
                bonus_after=s_bonus_after,
                bonus_amount_cents=0,
                batch_id=None,
                session_id=game_id,
                reverses_ledger_id=last_settle_void_id,
                note=f"{entry_note}（{side_desc}）"[:200],
            )
            new_settle_ledger_id = int(s_entry.id)
        member_row = session.get(SessionPlayer, member_id)
        if member_row is not None:
            if new_tea_ledger_id is not None:
                member_row.ledger_id = new_tea_ledger_id
            if new_settle_ledger_id is not None:
                member_row.settle_ledger_id = new_settle_ledger_id

    game = get_session_model(session, game_id, merchant_id)
    game.voided_at = None
    game.voided_by = None
    game.void_note = ""
    session.flush()

    detail = (
        f"恢复纯清包 {game_name}，重演 {len(targets)} 人输赢"
        if is_skip_tea
        else f"恢复场次 {game_name}，重扣 {len(targets)} 人茶水"
    )
    if clean_note:
        detail = f"{detail}（{clean_note}）"
    write_audit(
        session,
        merchant_id=merchant_id,
        user_id=actor.id,
        action="restore_session",
        target_type="session",
        target_id=game_id,
        detail=detail[:200],
        ip=ip,
    )
    checkin_rewards = (
        []
        if is_skip_tea
        else checkin_service.process_session_checkins(session, actor, game, ip=ip)
    )
    return {
        "restored": True,
        "session_id": game_id,
        "charged_player_count": len(targets),
        "checkin_rewards": checkin_rewards,
    }


def get_session_model(session: Session, session_id: int, merchant_id: int) -> GameSession:
    return scoped_get(session, GameSession, session_id, merchant_id, "找不到这个场次")


def list_sessions(
    session: Session,
    merchant_id: int,
    *,
    keyword: str = "",
    date_from: str | None = None,
    date_to: str | None = None,
    operator_id: int | None = None,
    mode: str | None = None,
    skip_tea: bool | None = None,
    page: int = 1,
    page_size: int = 20,
    actor_id: int | None = None,
    is_admin: bool = False,
    include_voided: bool = False,
) -> dict:
    page = max(1, int(page))
    page_size = min(200, max(1, int(page_size)))

    conditions = [GameSession.merchant_id == merchant_id]
    if not include_voided:
        conditions.append(GameSession.voided_at.is_(None))
    if operator_id is not None:
        conditions.append(GameSession.operator_id == int(operator_id))
    if mode in ("normal", "settle"):
        conditions.append(GameSession.mode == mode)
    if skip_tea is not None:
        conditions.append(GameSession.skip_tea.is_(bool(skip_tea)))
    text = (keyword or "").strip()
    if text:
        like = f"%{text}%"
        matched_players = (
            select(SessionPlayer.session_id)
            .join(Player, Player.id == SessionPlayer.player_id)
            .where(Player.game_id.like(like), Player.merchant_id == merchant_id)
        )
        conditions.append(
            or_(GameSession.name.like(like), GameSession.id.in_(matched_players))
        )
    try:
        if date_from:
            conditions.append(GameSession.played_at >= bound_start_text(date_from))
        if date_to:
            conditions.append(GameSession.played_at <= bound_end_text(date_to))
    except ValueError as exc:
        raise AppError("时间格式不正确，应为 YYYY-MM-DD 或 YYYY-MM-DD HH:MM") from exc

    total = int(
        session.scalar(
            select(func.count()).select_from(GameSession).where(*conditions)
        )
        or 0
    )
    games = list(
        session.scalars(
            select(GameSession)
            .where(*conditions)
            .order_by(GameSession.played_at.desc(), GameSession.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    )
    members: dict[int, list[SessionPlayer]] = {}
    if games:
        ids = [game.id for game in games]
        for item in session.scalars(
            select(SessionPlayer).where(SessionPlayer.session_id.in_(ids))
        ):
            members.setdefault(item.session_id, []).append(item)

    void_status = _void_status_map(
        session, merchant_id, games, members, actor_id=actor_id, is_admin=is_admin
    )
    items = []
    for game in games:
        row = session_row(game, members.get(game.id, []))
        can_void, block_reason, can_restore = void_status.get(
            int(game.id), (False, None, False)
        )
        row["voidable"] = can_void
        row["void_block_reason"] = block_reason
        row["restorable"] = can_restore
        items.append(row)

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def _void_status_map(
    session: Session,
    merchant_id: int,
    games: list[GameSession],
    members: dict[int, list[SessionPlayer]],
    *,
    actor_id: int | None,
    is_admin: bool,
) -> dict[int, tuple[bool, str | None, bool]]:
    """计算每个场次当前能否撤回、不可撤回原因，以及管理员能否恢复已撤回场次。"""
    result: dict[int, tuple[bool, str | None, bool]] = {}
    if not games:
        return result

    operator_ids = {int(game.operator_id) for game in games}
    salary_windows = _live_salary_windows(session, merchant_id, operator_ids)

    player_ids = {int(m.player_id) for rows in members.values() for m in rows}
    deleted_players: set[int] = set()
    if player_ids:
        deleted_players = set(
            int(pid)
            for pid in session.scalars(
                select(Player.id).where(
                    Player.merchant_id == merchant_id,
                    Player.id.in_(player_ids),
                    Player.deleted_at.is_not(None),
                )
            )
        )

    for game in games:
        gid = int(game.id)
        rows = members.get(gid, [])
        in_salary = (
            False
            if game.skip_tea
            else _in_salary_window(
                game.played_at, salary_windows.get(int(game.operator_id), [])
            )
        )
        has_deleted_or_empty = not rows or any(
            int(m.player_id) in deleted_players for m in rows
        )
        if game.voided_at is not None:
            can_restore = (
                bool(is_admin) and not in_salary and not has_deleted_or_empty
            )
            result[gid] = (False, "already_voided", can_restore)
            continue
        allowed = bool(is_admin) or (
            actor_id is not None and int(game.operator_id) == int(actor_id)
        )
        if not allowed:
            result[gid] = (False, "no_permission", False)
            continue
        if in_salary:
            result[gid] = (False, "salary_paid", False)
            continue
        if has_deleted_or_empty:
            result[gid] = (False, "player_deleted", False)
            continue
        result[gid] = (True, None, False)
    return result


def get_session_detail(
    session: Session,
    session_id: int,
    merchant_id: int,
    *,
    actor_id: int | None = None,
    is_admin: bool = False,
) -> dict:
    game = get_session_model(session, session_id, merchant_id)
    players = list(
        session.scalars(select(SessionPlayer).where(SessionPlayer.session_id == session_id))
    )
    data = session_row(game, players)
    can_void, block_reason, can_restore = _void_status_map(
        session,
        merchant_id,
        [game],
        {int(game.id): players},
        actor_id=actor_id,
        is_admin=is_admin,
    ).get(int(game.id), (False, None, False))
    data["voidable"] = can_void
    data["void_block_reason"] = block_reason
    data["restorable"] = can_restore
    return data

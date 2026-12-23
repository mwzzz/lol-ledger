"""把 ORM 对象整理成接口返回的字典。调用时数据库会话必须还开着。"""

from __future__ import annotations

from app.models import (
    AuditLog,
    GameSession,
    LedgerEntry,
    Player,
    SessionPlayer,
    User,
)
from app.services import session_images
from app.services.money import deposit_level, reason_label, signed_cents


def user_brief(user: User | None) -> dict | None:
    if user is None:
        return None
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name or user.username,
    }


def player_row(
    player: Player,
    *,
    low_cents: int,
    high_cents: int,
    last_active_at: str | None = None,
) -> dict:
    deposit_cents = int(player.deposit_cents)
    bonus_cents = int(player.bonus_cents)
    balance_cents = deposit_cents + bonus_cents
    custom_tea_cents = (
        int(player.custom_tea_cents) if player.custom_tea_cents is not None else None
    )
    return {
        "id": player.id,
        "game_id": player.game_id,
        "nickname": player.nickname,
        "account": player.account,
        "remark": player.remark,
        "is_blacklisted": bool(player.is_blacklisted),
        "custom_tea_cents": custom_tea_cents,
        "checkin_enrolled": bool(player.checkin_enrolled),
        "checkin_enrolled_on": player.checkin_enrolled_on,
        "deposit_cents": deposit_cents,
        "bonus_cents": bonus_cents,
        "balance_cents": balance_cents,
        "deposit_level": deposit_level(balance_cents, low_cents, high_cents),
        "games_played": int(player.games_played),
        "last_active_at": last_active_at or player.updated_at,
        "creator": user_brief(player.creator),
        "created_at": player.created_at,
    }


def player_option(player: Player) -> dict:
    deposit_cents = int(player.deposit_cents)
    bonus_cents = int(player.bonus_cents)
    custom_tea_cents = (
        int(player.custom_tea_cents) if player.custom_tea_cents is not None else None
    )
    return {
        "id": player.id,
        "game_id": player.game_id,
        "account": player.account,
        "is_blacklisted": bool(player.is_blacklisted),
        "custom_tea_cents": custom_tea_cents,
        "checkin_enrolled": bool(player.checkin_enrolled),
        "checkin_enrolled_on": player.checkin_enrolled_on,
        "deposit_cents": deposit_cents,
        "bonus_cents": bonus_cents,
        "balance_cents": deposit_cents + bonus_cents,
    }


def entry_row(
    entry: LedgerEntry,
    *,
    player: Player | None = None,
    operator: User | None = None,
    summary_operator: User | None = None,
    session: GameSession | None = None,
    counterparty: Player | None = None,
    player_game_id: str | None = None,
) -> dict:
    game_id = player_game_id or (player.game_id if player else "")
    data = {
        "id": entry.id,
        "created_at": entry.created_at,
        "reason": entry.reason,
        "reason_label": reason_label(entry.reason, counterparty.game_id if counterparty else None),
        "amount_cents": int(entry.amount_cents),
        "signed_amount_cents": signed_cents(entry.reason, int(entry.amount_cents)),
        "balance_before_cents": int(entry.balance_before_cents),
        "balance_after_cents": int(entry.balance_after_cents),
        "bonus_amount_cents": int(entry.bonus_amount_cents),
        "deposit_after_cents": int(entry.deposit_after_cents),
        "bonus_after_cents": int(entry.bonus_after_cents),
        "reverses_ledger_id": (
            int(entry.reverses_ledger_id) if entry.reverses_ledger_id is not None else None
        ),
        "note": entry.note,
        "player": {"id": entry.player_id, "game_id": game_id},
        "counterparty": (
            {"id": counterparty.id, "game_id": counterparty.game_id} if counterparty else None
        ),
        "session": (
            {"id": session.id, "name": session.name} if session else None
        ),
        "operator": user_brief(operator),
        "transfer_group_id": entry.transfer_group_id,
    }
    if summary_operator is not None:
        data["summary_operator"] = user_brief(summary_operator)
    return data


def session_player_row(item: SessionPlayer) -> dict:
    player = item.player
    return {
        "player_id": item.player_id,
        "game_id": player.game_id if player else "",
        "account": player.account if player else "",
        "tea_fee_cents": int(item.tea_fee_cents),
        "balance_before_cents": int(item.balance_before_cents),
        "balance_after_cents": int(item.balance_after_cents),
        "side": item.side or "",
        "settle_cents": int(item.settle_cents or 0),
    }


def session_row(
    session: GameSession,
    players: list[SessionPlayer] | None = None,
) -> dict:
    base_tea = 0 if session.skip_tea else int(session.tea_fee_cents)
    tea_total_cents = (
        0
        if session.skip_tea
        else (
            sum(int(item.tea_fee_cents) for item in players)
            if players is not None
            else base_tea * int(session.player_count)
        )
    )
    has_custom_tea = (
        False
        if session.skip_tea
        else any(int(item.tea_fee_cents) != base_tea for item in (players or []))
    )
    return {
        "id": session.id,
        "name": session.name,
        "played_at": session.played_at,
        "tea_fee_cents": base_tea,
        "tea_total_cents": tea_total_cents,
        "has_custom_tea": has_custom_tea,
        "mode": session.mode or "normal",
        "settle_stake_cents": int(session.settle_stake_cents or 0),
        "skip_tea": bool(session.skip_tea),
        "has_match_image": bool(session.match_image_path),
        "match_image_expired": bool(
            session.match_image_path
            and not session_images.image_file_exists(session.match_image_path)
        ),
        "external_game_id": session.external_game_id or None,
        "note": session.note,
        "player_count": int(session.player_count),
        "operator": user_brief(session.operator),
        "creator": user_brief(session.operator),
        "created_at": session.created_at,
        "voided": session.voided_at is not None,
        "voided_at": session.voided_at,
        "voided_by": user_brief(session.voider),
        "void_note": session.void_note or "",
        "players": [session_player_row(item) for item in (players or [])],
    }


def audit_row(log: AuditLog) -> dict:
    return {
        "id": log.id,
        "user_id": log.user_id,
        "action": log.action,
        "target_type": log.target_type,
        "target_id": log.target_id,
        "detail": log.detail,
        "ip": log.ip,
        "created_at": log.created_at,
    }


def entry_payload(
    session,
    entry: LedgerEntry,
    *,
    include_summary_operator: bool = False,
) -> dict:
    """单条流水的完整返回。调用时会话必须开着。"""
    from app.models import GameSession, Player, User

    player = session.get(Player, entry.player_id)
    operator = session.get(User, entry.operator_id)
    summary_operator = (
        session.get(User, entry.summary_operator_id)
        if include_summary_operator and entry.summary_operator_id is not None
        else None
    )
    counterparty = (
        session.get(Player, entry.counterparty_player_id)
        if entry.counterparty_player_id
        else None
    )
    game_session = session.get(GameSession, entry.session_id) if entry.session_id else None
    return entry_row(
        entry,
        player=player,
        operator=operator,
        summary_operator=summary_operator,
        session=game_session,
        counterparty=counterparty,
    )

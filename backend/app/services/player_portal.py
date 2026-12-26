"""玩家端业务：专属查询码/链接管理、玩家登录、个人账单/流水、全员 ID 评论墙（点赞/回复/匿名/管理）。"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
import secrets
import time

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.deps import Actor, PlayerActor
from app.errors import AppError, AuthError, ForbiddenError, NotFoundError, RateLimitError
from app.models import (
    GameSession,
    LedgerEntry,
    Merchant,
    Player,
    PlayerComment,
    PlayerCommentLike,
    SessionPlayer,
    User,
)
from app.security import create_player_token
from app.services import options, session_images
from app.services.audit import write_audit
from app.services.players import clean_text, get_player
from app.timeutil import now_cn, now_text

CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
CODE_LENGTH = 6
COMMENT_MAX_PER_MINUTE = 3
LOGIN_FAIL_WINDOW_SECONDS = 300
LOGIN_FAIL_MAX = 15

# 简单内存登录失败频控（按 IP），防暴力猜 6 位查询码
_login_failures: dict[str, list[float]] = defaultdict(list)


def clear_login_rate_limits() -> None:
    """测试辅助：清空登录频控记录。"""
    _login_failures.clear()


def _check_login_rate(ip: str) -> None:
    key = ip or "unknown"
    now = time.monotonic()
    recent = [ts for ts in _login_failures[key] if now - ts < LOGIN_FAIL_WINDOW_SECONDS]
    _login_failures[key] = recent
    if len(recent) >= LOGIN_FAIL_MAX:
        raise RateLimitError("尝试次数过多，请 5 分钟后再试")


def _record_login_failure(ip: str) -> None:
    key = ip or "unknown"
    _login_failures[key].append(time.monotonic())


def _generate_unique_token(session: Session) -> str:
    for _ in range(10):
        candidate = secrets.token_urlsafe(18)
        exists = session.scalar(
            select(Player.id).where(Player.portal_token == candidate)
        )
        if exists is None:
            return candidate
    raise AppError("生成查询链接失败，请重试")


def _generate_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def _player_brief_payload(player: Player, merchant_name: str) -> dict:
    return {
        "id": int(player.id),
        "game_id": player.game_id,
        "merchant_id": int(player.merchant_id),
        "merchant_name": merchant_name,
        "deposit_cents": int(player.deposit_cents),
        "bonus_cents": int(player.bonus_cents),
        "total_balance_cents": int(player.deposit_cents) + int(player.bonus_cents),
        "games_played": int(player.games_played),
        "honor_motto": player.honor_motto or "",
    }


def get_or_create_credential(
    session: Session,
    actor: Actor,
    player_id: int,
    *,
    reset: bool = False,
    ip: str = "",
) -> dict:
    """店员/管理员获取或首次生成玩家专属查询链接与查询码；仅管理员可重置。"""
    if reset and not actor.is_admin:
        raise ForbiddenError("只有管理员可以重置玩家查询码")

    player = get_player(session, player_id, actor.merchant_id)
    need_generate = reset or not player.portal_token or not player.portal_code
    if need_generate:
        player.portal_token = _generate_unique_token(session)
        player.portal_code = _generate_code()
        player.updated_at = now_text()
        session.flush()
        if reset:
            write_audit(
                session,
                merchant_id=actor.merchant_id,
                user_id=actor.id,
                action="reset_player_portal_code",
                target_type="player",
                target_id=player.id,
                detail=f"重置玩家 {player.game_id} 的玩家端查询链接与查询码",
                ip=ip,
            )

    return {
        "player_id": int(player.id),
        "game_id": player.game_id,
        "portal_token": player.portal_token,
        "portal_code": player.portal_code,
        "portal_path": f"/p?t={player.portal_token}",
        "portal_enabled": options.player_portal_enabled(session, actor.merchant_id),
    }


def _issue_login_response(session: Session, player: Player) -> dict:
    merchant = session.get(Merchant, player.merchant_id)
    if merchant is None or merchant.status != "active":
        raise AuthError("门店暂不可用")
    if not options.player_portal_enabled(session, merchant.id):
        raise ForbiddenError("门店暂未开放玩家端，请联系店长开启")
    if not player.portal_token:
        raise AuthError("查询链接已失效，请联系店员重新获取")

    access_token, expires_in = create_player_token(
        int(player.id), int(merchant.id), player.portal_token
    )
    return {
        "access_token": access_token,
        "expires_in": expires_in,
        "player": _player_brief_payload(player, merchant.name),
    }


def login_by_token(session: Session, token: str, *, ip: str = "") -> dict:
    _check_login_rate(ip)
    clean_tok = (token or "").strip()
    if not clean_tok:
        _record_login_failure(ip)
        raise AuthError("查询链接无效，请联系店员重新获取")

    player = session.scalar(
        select(Player).where(
            Player.portal_token == clean_tok,
            Player.deleted_at.is_(None),
        )
    )
    if player is None:
        _record_login_failure(ip)
        raise AuthError("查询链接无效或已重置，请联系店员重新获取")
    return _issue_login_response(session, player)


def login_by_code(
    session: Session, game_id: str, code: str, *, ip: str = ""
) -> dict:
    _check_login_rate(ip)
    clean_gid = (game_id or "").strip()
    clean_code = (code or "").strip().upper()
    if not clean_gid or not clean_code:
        _record_login_failure(ip)
        raise AuthError("请填写游戏 ID 和查询码")

    candidates = list(
        session.scalars(
            select(Player).where(
                func.lower(Player.game_id) == clean_gid.lower(),
                Player.portal_code == clean_code,
                Player.portal_token.is_not(None),
                Player.deleted_at.is_(None),
            )
        )
    )
    if not candidates:
        _record_login_failure(ip)
        raise AuthError("游戏 ID 或查询码不正确")

    # 优先选择已开启玩家端的活跃门店
    enabled_match: Player | None = None
    for cand in candidates:
        merchant = session.get(Merchant, cand.merchant_id)
        if merchant and merchant.status == "active" and options.player_portal_enabled(
            session, merchant.id
        ):
            enabled_match = cand
            break

    if enabled_match is None:
        raise ForbiddenError("门店暂未开放玩家端，请联系店长开启")
    return _issue_login_response(session, enabled_match)


def get_my_account(session: Session, player_actor: PlayerActor) -> dict:
    player = get_player(session, player_actor.id, player_actor.merchant_id)
    return _player_brief_payload(player, player_actor.merchant_name)


def get_my_ledger(
    session: Session,
    player_actor: PlayerActor,
    *,
    page: int = 1,
    page_size: int = 30,
) -> dict:
    """仅查询当前登录玩家本人的流水；隐藏 players.remark / 黑名单 / 专属茶水等内部信息。"""
    conds = [
        LedgerEntry.merchant_id == player_actor.merchant_id,
        LedgerEntry.player_id == player_actor.id,
    ]
    total = int(
        session.scalar(select(func.count()).select_from(LedgerEntry).where(*conds)) or 0
    )
    if total == 0:
        return {"items": [], "total": 0, "page": page, "page_size": page_size}

    offset = (page - 1) * page_size
    rows = list(
        session.scalars(
            select(LedgerEntry)
            .where(*conds)
            .order_by(desc(LedgerEntry.id))
            .offset(offset)
            .limit(page_size)
        )
    )

    session_ids = {int(r.session_id) for r in rows if r.session_id is not None}
    operator_ids = {int(r.operator_id) for r in rows}
    counterparty_ids = {
        int(r.counterparty_player_id)
        for r in rows
        if r.counterparty_player_id is not None
    }

    sessions_map = (
        {
            int(s.id): s
            for s in session.scalars(
                select(GameSession).where(GameSession.id.in_(session_ids))
            )
        }
        if session_ids
        else {}
    )
    users_map = (
        {
            int(u.id): u.display_name or u.username
            for u in session.scalars(select(User).where(User.id.in_(operator_ids)))
        }
        if operator_ids
        else {}
    )
    cp_map = (
        {
            int(p.id): p.game_id
            for p in session.scalars(select(Player).where(Player.id.in_(counterparty_ids)))
        }
        if counterparty_ids
        else {}
    )

    items = []
    for r in rows:
        sess_obj = (
            sessions_map.get(int(r.session_id)) if r.session_id is not None else None
        )
        is_settle = bool(sess_obj and sess_obj.mode == "settle")
        has_img = bool(is_settle and sess_obj and sess_obj.match_image_path)
        img_expired = bool(
            has_img
            and sess_obj
            and sess_obj.match_image_path
            and not session_images.image_file_exists(sess_obj.match_image_path)
        )
        items.append(
            {
                "id": int(r.id),
                "reason": r.reason,
                "amount_cents": int(r.amount_cents),
                "bonus_amount_cents": int(r.bonus_amount_cents),
                "balance_before_cents": int(r.balance_before_cents),
                "balance_after_cents": int(r.balance_after_cents),
                "deposit_after_cents": int(r.deposit_after_cents),
                "bonus_after_cents": int(r.bonus_after_cents),
                "session_id": int(r.session_id) if r.session_id is not None else None,
                "session_name": (sess_obj.name or f"场次 #{sess_obj.id}")
                if sess_obj is not None
                else "",
                "has_match_image": has_img,
                "match_image_expired": img_expired,
                "counterparty_game_id": cp_map.get(int(r.counterparty_player_id), "")
                if r.counterparty_player_id is not None
                else "",
                "operator_name": users_map.get(int(r.operator_id), ""),
                "note": r.note or "",
                "created_at": r.created_at,
            }
        )
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def get_my_session_match_image(
    session: Session,
    player_actor: PlayerActor,
    session_id: int,
) -> tuple[bytes, str]:
    """玩家端查看自己参与场次的战绩图（严禁跨玩家/跨商家偷窥）。"""
    game = session.get(GameSession, int(session_id))
    if game is None or int(game.merchant_id) != int(player_actor.merchant_id):
        raise NotFoundError("找不到这个场次")
    if game.mode != "settle":
        raise NotFoundError("该场次没有可查看的战绩图")
    participated = session.scalar(
        select(SessionPlayer.id).where(
            SessionPlayer.session_id == int(game.id),
            SessionPlayer.player_id == int(player_actor.id),
        )
    )
    if participated is None:
        raise NotFoundError("只能查看本人参与场次的战绩图")
    return session_images.read_match_image(game)


def list_wall(
    session: Session,
    merchant_id: int,
    *,
    q: str = "",
) -> dict:
    """全员 ID 墙：本店所有未删除、非黑名单玩家，先按评论总数降序、同评论数（含无评论）按总局数降序。"""
    conds = [
        Player.merchant_id == merchant_id,
        Player.deleted_at.is_(None),
        Player.is_blacklisted.is_(False),
    ]
    keyword = (q or "").strip()
    if keyword:
        conds.append(Player.game_id.contains(keyword))

    players = list(session.scalars(select(Player).where(*conds)))
    if not players:
        return {
            "items": [],
            "max_comment_count": 0,
            "total_players": 0,
            "total_comments": 0,
        }

    player_ids = [int(p.id) for p in players]
    counts_rows = session.execute(
        select(PlayerComment.target_player_id, func.count())
        .where(
            PlayerComment.merchant_id == merchant_id,
            PlayerComment.target_player_id.in_(player_ids),
            PlayerComment.deleted_at.is_(None),
        )
        .group_by(PlayerComment.target_player_id)
    ).all()
    counts = {int(pid): int(cnt) for pid, cnt in counts_rows}

    items = [
        {
            "id": int(p.id),
            "game_id": p.game_id,
            "comment_count": counts.get(int(p.id), 0),
        }
        for p in players
    ]
    games_by_id = {int(p.id): int(p.games_played or 0) for p in players}
    items.sort(
        key=lambda item: (
            -item["comment_count"],
            -games_by_id[item["id"]],
            item["game_id"],
            item["id"],
        )
    )
    max_count = max((item["comment_count"] for item in items), default=0)
    total_comments = sum(item["comment_count"] for item in items)
    return {
        "items": items,
        "max_comment_count": max_count,
        "total_players": len(items),
        "total_comments": total_comments,
    }


def _get_wall_target_or_404(
    session: Session, merchant_id: int, target_player_id: int
) -> Player:
    player = session.get(Player, int(target_player_id))
    if (
        player is None
        or int(player.merchant_id) != merchant_id
        or player.deleted_at is not None
        or player.is_blacklisted
    ):
        raise NotFoundError("找不到该玩家")
    return player


def _serialize_comment(
    comment: PlayerComment,
    *,
    players_map: dict[int, Player],
    liked_ids: set[int],
    viewer_player_id: int | None,
    reveal_anonymous: bool,
    replies: list[dict] | None = None,
) -> dict:
    author = players_map.get(int(comment.author_player_id))
    author_game_id = author.game_id if author else "未知玩家"
    is_anon = bool(comment.is_anonymous)
    reply_to = (
        players_map.get(int(comment.reply_to_player_id))
        if comment.reply_to_player_id is not None
        else None
    )
    can_delete = reveal_anonymous or (
        viewer_player_id is not None
        and int(comment.author_player_id) == int(viewer_player_id)
    )
    data = {
        "id": int(comment.id),
        "target_player_id": int(comment.target_player_id),
        "parent_id": int(comment.parent_id) if comment.parent_id is not None else None,
        "content": comment.content,
        "is_anonymous": is_anon,
        "author_player_id": None if is_anon else int(comment.author_player_id),
        "author_name": "匿名玩家" if is_anon else author_game_id,
        "real_author_game_id": author_game_id if (is_anon and reveal_anonymous) else None,
        "reply_to_name": reply_to.game_id if reply_to is not None else None,
        "like_count": int(comment.like_count),
        "liked": int(comment.id) in liked_ids,
        "can_delete": can_delete,
        "created_at": comment.created_at,
    }
    if replies is not None:
        data["replies"] = replies
    return data


def list_comments(
    session: Session,
    merchant_id: int,
    target_player_id: int,
    *,
    viewer_player_id: int | None = None,
    reveal_anonymous: bool = False,
) -> dict:
    """获取某位玩家的全部主评论及单层楼中楼回复。"""
    target = _get_wall_target_or_404(session, merchant_id, target_player_id)
    rows = list(
        session.scalars(
            select(PlayerComment)
            .where(
                PlayerComment.merchant_id == merchant_id,
                PlayerComment.target_player_id == target.id,
                PlayerComment.deleted_at.is_(None),
            )
            .order_by(PlayerComment.id.asc())
        )
    )
    if not rows:
        return {
            "target": {
                "id": int(target.id),
                "game_id": target.game_id,
                "honor_motto": target.honor_motto or "",
            },
            "total_count": 0,
            "items": [],
        }

    player_ids: set[int] = set()
    comment_ids: list[int] = []
    for row in rows:
        comment_ids.append(int(row.id))
        player_ids.add(int(row.author_player_id))
        if row.reply_to_player_id is not None:
            player_ids.add(int(row.reply_to_player_id))

    players_map = {
        int(p.id): p
        for p in session.scalars(select(Player).where(Player.id.in_(player_ids)))
    }
    liked_ids: set[int] = set()
    if viewer_player_id is not None and comment_ids:
        liked_ids = set(
            session.scalars(
                select(PlayerCommentLike.comment_id).where(
                    PlayerCommentLike.merchant_id == merchant_id,
                    PlayerCommentLike.player_id == viewer_player_id,
                    PlayerCommentLike.comment_id.in_(comment_ids),
                )
            )
        )

    roots: list[PlayerComment] = []
    replies_by_parent: dict[int, list[PlayerComment]] = defaultdict(list)
    for row in rows:
        if row.parent_id is None:
            roots.append(row)
        else:
            replies_by_parent[int(row.parent_id)].append(row)

    # 主评论按最新在前，楼中楼回复按时间正序
    roots.sort(key=lambda r: int(r.id), reverse=True)
    items = []
    for root in roots:
        child_list = [
            _serialize_comment(
                child,
                players_map=players_map,
                liked_ids=liked_ids,
                viewer_player_id=viewer_player_id,
                reveal_anonymous=reveal_anonymous,
            )
            for child in replies_by_parent.get(int(root.id), [])
        ]
        items.append(
            _serialize_comment(
                root,
                players_map=players_map,
                liked_ids=liked_ids,
                viewer_player_id=viewer_player_id,
                reveal_anonymous=reveal_anonymous,
                replies=child_list,
            )
        )

    return {
        "target": {
            "id": int(target.id),
            "game_id": target.game_id,
            "honor_motto": target.honor_motto or "",
        },
        "total_count": len(rows),
        "items": items,
    }


def create_comment(
    session: Session,
    player_actor: PlayerActor,
    target_player_id: int,
    *,
    content: str,
    is_anonymous: bool = False,
    parent_id: int | None = None,
    reply_to_player_id: int | None = None,
) -> dict:
    target = _get_wall_target_or_404(session, player_actor.merchant_id, target_player_id)
    clean_content = clean_text(content, "评论内容", 200)
    if not clean_content:
        raise AppError("评论内容不能为空")

    # 防刷频控：每分钟最多 3 条
    cutoff = (now_cn() - timedelta(seconds=60)).isoformat(timespec="seconds")
    recent_count = int(
        session.scalar(
            select(func.count())
            .select_from(PlayerComment)
            .where(
                PlayerComment.merchant_id == player_actor.merchant_id,
                PlayerComment.author_player_id == player_actor.id,
                PlayerComment.deleted_at.is_(None),
                PlayerComment.created_at >= cutoff,
            )
        )
        or 0
    )
    if recent_count >= COMMENT_MAX_PER_MINUTE:
        raise RateLimitError(
            f"发评太快了，请稍后再试（每分钟最多 {COMMENT_MAX_PER_MINUTE} 条）"
        )

    resolved_parent_id: int | None = None
    resolved_reply_to: int | None = None
    if parent_id is not None:
        parent = session.get(PlayerComment, int(parent_id))
        if (
            parent is None
            or int(parent.merchant_id) != player_actor.merchant_id
            or int(parent.target_player_id) != int(target.id)
            or parent.deleted_at is not None
        ):
            raise NotFoundError("要回复的评论不存在或已删除")
        if parent.parent_id is not None:
            raise AppError("暂只支持单层楼中楼回复，请直接回复主评论")
        resolved_parent_id = int(parent.id)
        if reply_to_player_id is not None:
            rt = session.get(Player, int(reply_to_player_id))
            if rt is not None and int(rt.merchant_id) == player_actor.merchant_id:
                resolved_reply_to = int(rt.id)

    comment = PlayerComment(
        merchant_id=player_actor.merchant_id,
        target_player_id=int(target.id),
        author_player_id=int(player_actor.id),
        parent_id=resolved_parent_id,
        reply_to_player_id=resolved_reply_to,
        content=clean_content,
        is_anonymous=bool(is_anonymous),
        like_count=0,
        created_at=now_text(),
    )
    session.add(comment)
    session.flush()

    pids = {int(player_actor.id)}
    if resolved_reply_to is not None:
        pids.add(resolved_reply_to)
    players_map = {
        int(p.id): p for p in session.scalars(select(Player).where(Player.id.in_(pids)))
    }
    return _serialize_comment(
        comment,
        players_map=players_map,
        liked_ids=set(),
        viewer_player_id=player_actor.id,
        reveal_anonymous=False,
        replies=[] if resolved_parent_id is None else None,
    )


def _soft_delete_comment_tree(
    session: Session,
    comment: PlayerComment,
    *,
    by_user_id: int | None = None,
    by_player_id: int | None = None,
) -> int:
    stamp = now_text()
    comment.deleted_at = stamp
    comment.deleted_by_user_id = by_user_id
    comment.deleted_by_player_id = by_player_id
    deleted = 1
    if comment.parent_id is None:
        children = list(
            session.scalars(
                select(PlayerComment).where(
                    PlayerComment.parent_id == comment.id,
                    PlayerComment.deleted_at.is_(None),
                )
            )
        )
        for child in children:
            child.deleted_at = stamp
            child.deleted_by_user_id = by_user_id
            child.deleted_by_player_id = by_player_id
            deleted += 1
    session.flush()
    return deleted


def delete_comment_by_player(
    session: Session, player_actor: PlayerActor, comment_id: int
) -> dict:
    comment = session.get(PlayerComment, int(comment_id))
    if (
        comment is None
        or int(comment.merchant_id) != player_actor.merchant_id
        or comment.deleted_at is not None
    ):
        raise NotFoundError("找不到该评论")
    if int(comment.author_player_id) != int(player_actor.id):
        raise ForbiddenError("只能删除自己发表的评论")
    deleted = _soft_delete_comment_tree(
        session, comment, by_player_id=player_actor.id
    )
    return {"ok": True, "deleted_count": deleted}


def delete_comment_by_admin(
    session: Session, actor: Actor, comment_id: int, *, ip: str = ""
) -> dict:
    if not actor.is_admin:
        raise ForbiddenError("只有门店管理员可以删除他人评论")
    comment = session.get(PlayerComment, int(comment_id))
    if (
        comment is None
        or int(comment.merchant_id) != actor.merchant_id
        or comment.deleted_at is not None
    ):
        raise NotFoundError("找不到该评论")

    deleted = _soft_delete_comment_tree(session, comment, by_user_id=actor.id)
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="delete_player_comment",
        target_type="player_comment",
        target_id=comment.id,
        detail=f"删除玩家评论 #{comment.id}（共移除 {deleted} 条）",
        ip=ip,
    )
    return {"ok": True, "deleted_count": deleted}


def toggle_like(
    session: Session, player_actor: PlayerActor, comment_id: int
) -> dict:
    comment = session.get(PlayerComment, int(comment_id))
    if (
        comment is None
        or int(comment.merchant_id) != player_actor.merchant_id
        or comment.deleted_at is not None
    ):
        raise NotFoundError("找不到该评论")

    existing = session.get(PlayerCommentLike, (int(comment.id), int(player_actor.id)))
    if existing is not None:
        session.delete(existing)
        comment.like_count = max(0, int(comment.like_count) - 1)
        liked = False
    else:
        session.add(
            PlayerCommentLike(
                comment_id=int(comment.id),
                player_id=int(player_actor.id),
                merchant_id=player_actor.merchant_id,
                created_at=now_text(),
            )
        )
        comment.like_count = int(comment.like_count) + 1
        liked = True
    session.flush()
    return {
        "comment_id": int(comment.id),
        "liked": liked,
        "like_count": int(comment.like_count),
    }

"""玩家端与玩家墙路由。

包含两部分：
1. `/player-portal/*`：玩家端独立接口（登录公开，其余校验 PlayerActor，与店员端完全隔离）
2. `/players/{id}/portal-credential` 与 `/player-wall/*`：店员/管理员端配套管理接口
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.deps import (
    Actor,
    PlayerActor,
    client_ip,
    get_current_player,
    get_current_user,
    get_read_db,
    get_write_db,
    require_admin,
)
from app.schemas import (
    HonorMottoIn,
    HonorReactionIn,
    PlayerCommentCreateIn,
    PlayerPortalCodeLoginIn,
    PlayerPortalTokenLoginIn,
)
from app.services import checkin as checkin_service
from app.services import honors as honors_service
from app.services import lottery as lottery_service
from app.services import player_portal as portal_service

router = APIRouter(tags=["玩家端"])


# ---------------------------------------------------------------- 玩家端登录与自助接口


@router.post("/player-portal/login/token")
def player_login_by_token(
    payload: PlayerPortalTokenLoginIn,
    request: Request,
    session: Session = Depends(get_read_db),
) -> dict:
    return portal_service.login_by_token(
        session, payload.token, ip=client_ip(request)
    )


@router.post("/player-portal/login/code")
def player_login_by_code(
    payload: PlayerPortalCodeLoginIn,
    request: Request,
    session: Session = Depends(get_read_db),
) -> dict:
    return portal_service.login_by_code(
        session, payload.game_id, payload.code, ip=client_ip(request)
    )


@router.get("/player-portal/me")
def player_me(
    player_actor: PlayerActor = Depends(get_current_player),
    session: Session = Depends(get_read_db),
) -> dict:
    return portal_service.get_my_account(session, player_actor)


@router.get("/player-portal/me/ledger")
def player_my_ledger(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
    player_actor: PlayerActor = Depends(get_current_player),
    session: Session = Depends(get_read_db),
) -> dict:
    return portal_service.get_my_ledger(
        session, player_actor, page=page, page_size=page_size
    )


@router.get("/player-portal/me/sessions/{session_id}/match-image")
def player_my_session_match_image(
    session_id: int,
    player_actor: PlayerActor = Depends(get_current_player),
    session: Session = Depends(get_read_db),
) -> Response:
    content, mime = portal_service.get_my_session_match_image(
        session, player_actor, session_id
    )
    return Response(
        content=content,
        media_type=mime,
        headers={"Cache-Control": "private, max-age=86400"},
    )


@router.get("/player-portal/me/checkin")
def player_my_checkin(
    player_actor: PlayerActor = Depends(get_current_player),
    session: Session = Depends(get_read_db),
) -> dict:
    return checkin_service.get_player_status(
        session, player_actor.merchant_id, player_actor.id
    )


@router.get("/player-portal/me/lottery")
def player_my_lottery(
    player_actor: PlayerActor = Depends(get_current_player),
    session: Session = Depends(get_read_db),
) -> dict:
    return lottery_service.get_player_status(
        session, player_actor.merchant_id, player_actor.id
    )


@router.post("/player-portal/me/lottery/draw")
def player_draw_lottery(
    request: Request,
    player_actor: PlayerActor = Depends(get_current_player),
    session: Session = Depends(get_write_db),
) -> dict:
    return lottery_service.perform_draw(
        session, player_actor, ip=client_ip(request)
    )


@router.get("/player-portal/me/honor")
def player_my_honor(
    period: str = Query(default="season", max_length=16),
    player_actor: PlayerActor = Depends(get_current_player),
    session: Session = Depends(get_read_db),
) -> dict:
    return honors_service.get_player_status(
        session, player_actor.merchant_id, player_actor.id, period=period
    )


@router.get("/player-portal/honors")
def player_honors(
    period: str = Query(default="season", max_length=16),
    sort: str = Query(default="score", max_length=16),
    tier: str = Query(default="", max_length=16),
    q: str = Query(default="", max_length=64),
    player_actor: PlayerActor = Depends(get_current_player),
    session: Session = Depends(get_read_db),
) -> dict:
    return honors_service.get_portal_board(
        session,
        player_actor.merchant_id,
        viewer_player_id=player_actor.id,
        period=period,
        sort_by=sort,
        tier=tier,
        q=q,
    )


@router.get("/player-portal/honors/{target_player_id}/profile")
def player_honor_profile(
    target_player_id: int,
    period: str = Query(default="season", max_length=16),
    player_actor: PlayerActor = Depends(get_current_player),
    session: Session = Depends(get_read_db),
) -> dict:
    return honors_service.get_player_profile(
        session,
        player_actor.merchant_id,
        player_actor.id,
        target_player_id,
        period=period,
    )


@router.post("/player-portal/honors/{target_player_id}/react")
def player_honor_react(
    target_player_id: int,
    payload: HonorReactionIn,
    player_actor: PlayerActor = Depends(get_current_player),
    session: Session = Depends(get_write_db),
) -> dict:
    return honors_service.toggle_reaction(
        session,
        player_actor,
        target_player_id,
        payload.reaction_type,
    )


@router.put("/player-portal/me/honor-motto")
def player_update_honor_motto(
    payload: HonorMottoIn,
    player_actor: PlayerActor = Depends(get_current_player),
    session: Session = Depends(get_write_db),
) -> dict:
    return honors_service.update_honor_motto(
        session, player_actor, payload.motto
    )


@router.get("/player-portal/wall")
def player_wall(
    q: str = Query(default="", max_length=64),
    player_actor: PlayerActor = Depends(get_current_player),
    session: Session = Depends(get_read_db),
) -> dict:
    return portal_service.list_wall(session, player_actor.merchant_id, q=q)


@router.get("/player-portal/wall/{target_player_id}/comments")
def player_wall_comments(
    target_player_id: int,
    player_actor: PlayerActor = Depends(get_current_player),
    session: Session = Depends(get_read_db),
) -> dict:
    return portal_service.list_comments(
        session,
        player_actor.merchant_id,
        target_player_id,
        viewer_player_id=player_actor.id,
        reveal_anonymous=False,
    )


@router.post("/player-portal/wall/{target_player_id}/comments", status_code=201)
def player_create_comment(
    target_player_id: int,
    payload: PlayerCommentCreateIn,
    player_actor: PlayerActor = Depends(get_current_player),
    session: Session = Depends(get_write_db),
) -> dict:
    return portal_service.create_comment(
        session,
        player_actor,
        target_player_id,
        content=payload.content,
        is_anonymous=payload.is_anonymous,
        parent_id=payload.parent_id,
        reply_to_player_id=payload.reply_to_player_id,
    )


@router.delete("/player-portal/comments/{comment_id}")
def player_delete_comment(
    comment_id: int,
    player_actor: PlayerActor = Depends(get_current_player),
    session: Session = Depends(get_write_db),
) -> dict:
    return portal_service.delete_comment_by_player(session, player_actor, comment_id)


@router.post("/player-portal/comments/{comment_id}/like")
def player_toggle_like(
    comment_id: int,
    player_actor: PlayerActor = Depends(get_current_player),
    session: Session = Depends(get_write_db),
) -> dict:
    return portal_service.toggle_like(session, player_actor, comment_id)


# ---------------------------------------------------------------- 门店端配套接口


@router.post("/players/{player_id}/portal-credential")
def issue_player_credential(
    player_id: int,
    request: Request,
    reset: bool = Query(default=False),
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return portal_service.get_or_create_credential(
        session,
        actor,
        player_id,
        reset=reset,
        ip=client_ip(request),
    )


@router.get("/player-wall")
def staff_player_wall(
    q: str = Query(default="", max_length=64),
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return portal_service.list_wall(session, actor.merchant_id, q=q)


@router.get("/player-wall/{target_player_id}/comments")
def staff_player_wall_comments(
    target_player_id: int,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return portal_service.list_comments(
        session,
        actor.merchant_id,
        target_player_id,
        viewer_player_id=None,
        reveal_anonymous=actor.is_admin,
    )


@router.delete("/player-wall/comments/{comment_id}")
def admin_delete_player_comment(
    comment_id: int,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    return portal_service.delete_comment_by_admin(
        session, actor, comment_id, ip=client_ip(request)
    )


@router.delete("/player-wall/{target_player_id}/honor-motto")
def admin_clear_player_honor_motto(
    target_player_id: int,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    return honors_service.clear_honor_motto_by_admin(
        session, actor, target_player_id, ip=client_ip(request)
    )

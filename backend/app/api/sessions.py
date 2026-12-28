"""场次接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from sqlalchemy.orm import Session

from app.deps import (
    Actor,
    client_ip,
    get_current_user,
    get_read_db,
    get_write_db,
    require_admin,
)
from app.schemas import (
    SessionCreateIn,
    SessionPreviewIn,
    SessionVoidIn,
    SettleCreateIn,
    SettlePreviewIn,
)
from app.services import session_images
from app.services import sessions as session_service

router = APIRouter(prefix="/sessions", tags=["场次"])


@router.get("")
def list_sessions(
    keyword: str = "",
    date_from: str | None = None,
    date_to: str | None = None,
    page: int = 1,
    page_size: int = 20,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return session_service.list_sessions(
        session,
        actor.merchant_id,
        keyword=keyword,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
        actor_id=actor.id,
        is_admin=actor.is_admin,
    )


@router.post("/preview")
def preview(
    payload: SessionPreviewIn,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return session_service.preview_session(
        session, actor.merchant_id, payload.player_ids, payload.tea_fee_cents
    )


@router.post("/settle/preview")
def preview_settle(
    payload: SettlePreviewIn,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return session_service.preview_settle_session(
        session,
        actor.merchant_id,
        payload.winner_ids,
        payload.loser_ids,
        payload.tea_only_ids,
        skip_tea=payload.skip_tea,
        external_game_id=payload.external_game_id,
        settle_stake_cents=payload.settle_stake_cents,
        tea_fee_cents=payload.tea_fee_cents,
    )


@router.post("/settle", status_code=201)
def create_settle(
    payload: SettleCreateIn,
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return session_service.create_settle_session(
        session,
        actor,
        winner_ids=payload.winner_ids,
        loser_ids=payload.loser_ids,
        tea_only_ids=payload.tea_only_ids,
        skip_tea=payload.skip_tea,
        external_game_id=payload.external_game_id,
        settle_stake_cents=payload.settle_stake_cents,
        tea_fee_cents=payload.tea_fee_cents,
        name=payload.name,
        played_at=payload.played_at,
        note=payload.note,
        ip=client_ip(request),
    )


@router.get("/{session_id}")
def get_session(
    session_id: int,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return session_service.get_session_detail(
        session,
        session_id,
        actor.merchant_id,
        actor_id=actor.id,
        is_admin=actor.is_admin,
    )


@router.post("/{session_id}/match-image", status_code=201)
def upload_match_image(
    session_id: int,
    file: UploadFile = File(...),
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    content = file.file.read(session_images.MAX_SESSION_IMAGE_BYTES + 1)
    return session_images.save_match_image(session, actor, session_id, content)


@router.get("/{session_id}/match-image")
def get_match_image(
    session_id: int,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> Response:
    game = session_service.get_session_model(session, session_id, actor.merchant_id)
    content, mime = session_images.read_match_image(game)
    return Response(
        content=content,
        media_type=mime,
        headers={"Cache-Control": "private, max-age=86400"},
    )


@router.post("/{session_id}/void")
def void_session(
    session_id: int,
    request: Request,
    payload: SessionVoidIn | None = None,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    """撤回未发薪的一局：软标记场次已撤回，并写正向 session_void 流水把押金/赠金原路退回、局数 -1。"""
    return session_service.void_session(
        session,
        actor,
        session_id,
        note=payload.note if payload else "",
        ip=client_ip(request),
    )


@router.post("/{session_id}/restore")
def restore_session(
    session_id: int,
    request: Request,
    payload: SessionVoidIn | None = None,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    """管理员恢复误撤回的场次：按原茶水重扣并恢复场次有效状态。"""
    return session_service.restore_session(
        session,
        actor,
        session_id,
        note=payload.note if payload else "",
        ip=client_ip(request),
    )


@router.post("", status_code=201)
def create_session(
    payload: SessionCreateIn,
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return session_service.open_session(
        session,
        actor,
        name=payload.name,
        played_at=payload.played_at,
        note=payload.note,
        tea_fee_cents=payload.tea_fee_cents,
        player_ids=payload.player_ids,
        ip=client_ip(request),
    )

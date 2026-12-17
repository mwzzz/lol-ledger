"""小工具「报名名单」接口。店内所有登录账号（店长/店员）均可查看与编辑。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.deps import Actor, client_ip, get_current_user, get_read_db, get_write_db
from app.errors import AppError
from app.schemas import (
    RosterColumnIn,
    RosterEntryCreateIn,
    RosterEntryUpdateIn,
    RosterSortIn,
    RosterTitleUpdateIn,
)
from app.services import roster as roster_service

router = APIRouter(prefix="/tools/roster", tags=["报名名单"])
public_router = APIRouter(prefix="/public", tags=["公开接口"])


@router.get("")
def get_roster(
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return roster_service.get_roster(session, actor.merchant_id)


@router.patch("/title")
def update_title(
    payload: RosterTitleUpdateIn,
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return roster_service.update_title(
        session, actor, payload.title, ip=client_ip(request)
    )


@router.post("/columns", status_code=201)
def add_column(
    payload: RosterColumnIn,
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return roster_service.add_column(
        session, actor, payload.label, ip=client_ip(request)
    )


@router.patch("/columns/{col_key}")
def rename_column(
    col_key: str,
    payload: RosterColumnIn,
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return roster_service.rename_column(
        session, actor, col_key, payload.label, ip=client_ip(request)
    )


@router.delete("/columns/{col_key}")
def delete_column(
    col_key: str,
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return roster_service.delete_column(
        session, actor, col_key, ip=client_ip(request)
    )


@router.post("/entries", status_code=201)
def create_entry(
    payload: RosterEntryCreateIn,
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return roster_service.create_entry(
        session,
        actor,
        game_id=payload.game_id,
        rank_text=payload.rank_text,
        role_text=payload.role_text,
        extra_values=payload.extra_values,
        ip=client_ip(request),
    )


@router.patch("/entries/{entry_id}")
def update_entry(
    entry_id: int,
    payload: RosterEntryUpdateIn,
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return roster_service.update_entry(
        session,
        actor,
        entry_id,
        game_id=payload.game_id,
        rank_text=payload.rank_text,
        role_text=payload.role_text,
        extra_values=payload.extra_values,
        ip=client_ip(request),
    )


@router.delete("/entries")
def clear_entries(
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return roster_service.clear_entries(session, actor, ip=client_ip(request))


@router.delete("/entries/{entry_id}")
def delete_entry(
    entry_id: int,
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return roster_service.delete_entry(
        session, actor, entry_id, ip=client_ip(request)
    )


@router.post("/sort")
def sort_entries(
    payload: RosterSortIn,
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return roster_service.sort_entries(
        session, actor, payload.by, ip=client_ip(request)
    )


@router.post("/poster", status_code=201)
async def upload_poster(
    request: Request,
    file: UploadFile = File(...),
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    data = await file.read(roster_service.MAX_POSTER_BYTES + 1)
    if len(data) > roster_service.MAX_POSTER_BYTES:
        raise AppError("赛事海报不能超过 8 MB")
    return roster_service.upload_poster(
        session,
        actor,
        file_name=file.filename or "poster.png",
        data=data,
        ip=client_ip(request),
    )


@router.delete("/poster")
def delete_poster(
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return roster_service.delete_poster(session, actor, ip=client_ip(request))


@router.get("/poster")
def get_poster(
    actor: Actor = Depends(get_current_user),
) -> FileResponse:
    path, mime_type = roster_service.get_poster_file(actor.merchant_id)
    return FileResponse(
        path=path,
        media_type=mime_type,
        headers={"Cache-Control": "private, no-cache"},
    )


@public_router.get("/roster")
def get_public_roster(
    session: Session = Depends(get_read_db),
) -> dict:
    return roster_service.get_public_roster(
        session, settings.public_roster_merchant_name
    )


@public_router.get("/roster/poster")
def get_public_roster_poster(
    session: Session = Depends(get_read_db),
) -> FileResponse:
    path, mime_type = roster_service.get_public_poster_file(
        session, settings.public_roster_merchant_name
    )
    return FileResponse(
        path=path,
        media_type=mime_type,
        headers={"Cache-Control": "public, max-age=60"},
    )

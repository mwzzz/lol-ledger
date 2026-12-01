"""小工具「报名名单」接口。店内所有登录账号（店长/店员）均可查看与编辑。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.deps import Actor, client_ip, get_current_user, get_read_db, get_write_db
from app.schemas import (
    RosterColumnIn,
    RosterEntryCreateIn,
    RosterEntryUpdateIn,
    RosterSortIn,
    RosterTitleUpdateIn,
)
from app.services import roster as roster_service

router = APIRouter(prefix="/tools/roster", tags=["报名名单"])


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

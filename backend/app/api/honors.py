"""荣誉榜接口：后台总览/配置、官网公开荣誉榜。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.config import settings
from app.deps import (
    Actor,
    client_ip,
    get_current_user,
    get_read_db,
    get_write_db,
    require_admin,
)
from app.schemas import HonorConfigUpdateIn
from app.services import honors as honors_service

router = APIRouter(prefix="/honors", tags=["荣誉榜"])
public_router = APIRouter(prefix="/public", tags=["公开接口"])


@router.get("/overview")
def honors_overview(
    period: str = Query(default="season", max_length=16),
    date_from: str | None = Query(default=None, max_length=16),
    date_to: str | None = Query(default=None, max_length=16),
    sort: str = Query(default="score", max_length=16),
    tier: str = Query(default="", max_length=16),
    q: str = Query(default="", max_length=64),
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return honors_service.get_overview(
        session,
        actor.merchant_id,
        period=period,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort,
        tier=tier,
        q=q,
    )


@router.put("/config")
def update_honors_config(
    payload: HonorConfigUpdateIn,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    return honors_service.update_config(
        session,
        actor,
        fields_set=set(payload.model_fields_set),
        payload=payload.model_dump(),
        ip=client_ip(request),
    )


@public_router.get("/honors")
def public_honors(
    period: str = Query(default="season", max_length=16),
    sort: str = Query(default="score", max_length=16),
    tier: str = Query(default="", max_length=16),
    q: str = Query(default="", max_length=64),
    session: Session = Depends(get_read_db),
) -> dict:
    return honors_service.get_public_board(
        session,
        settings.public_roster_merchant_name,
        period=period,
        sort_by=sort,
        tier=tier,
        q=q,
    )

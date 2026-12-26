"""频道签到活动接口：总览、奖励历史（店员/管理员可读）与活动配置（仅管理员可写）。"""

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
from app.schemas import CheckinConfigUpdateIn, CheckinManualIn
from app.services import checkin as checkin_service

router = APIRouter(prefix="/checkin", tags=["频道签到"])
public_router = APIRouter(prefix="/public", tags=["公开接口"])


@router.get("/overview")
def checkin_overview(
    q: str = Query(default="", max_length=64),
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return checkin_service.list_overview(session, actor.merchant_id, q=q)


@router.put("/config")
def update_checkin_config(
    payload: CheckinConfigUpdateIn,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    fields = payload.model_fields_set
    return checkin_service.update_config(
        session,
        actor,
        enabled=payload.enabled if "enabled" in fields else None,
        start_date=payload.start_date if "start_date" in fields else None,
        reward_operator_id=payload.reward_operator_id,
        update_reward_operator="reward_operator_id" in fields,
        milestones=(
            [item.model_dump() for item in payload.milestones]
            if "milestones" in fields and payload.milestones is not None
            else None
        ),
        ip=client_ip(request),
    )


@router.post("/manual")
def checkin_manual(
    payload: CheckinManualIn,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    return checkin_service.manual_checkin(
        session,
        actor,
        player_id=payload.player_id,
        checked_on=payload.checked_on,
        note=payload.note,
        ip=client_ip(request),
    )


@router.get("/rewards")
def checkin_rewards(
    achieved_on: str | None = Query(default=None, max_length=16),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return checkin_service.list_rewards(
        session,
        actor.merchant_id,
        achieved_on=achieved_on,
        page=page,
        page_size=page_size,
    )


@public_router.get("/checkin-rewards")
def public_checkin_rewards(
    limit: int = Query(default=30, ge=1, le=100),
    session: Session = Depends(get_read_db),
) -> dict:
    return checkin_service.list_public_rewards(
        session, settings.public_roster_merchant_name, limit=limit
    )

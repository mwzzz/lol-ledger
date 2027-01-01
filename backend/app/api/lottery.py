"""幸运抽奖管理端接口：总览与记录（店员/管理员可读），配置/奖池/核销（仅管理员可写）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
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
    LotteryConfigUpdateIn,
    LotteryGrantCreateIn,
    LotteryPrizesUpdateIn,
    LotteryRedeemIn,
)
from app.services import lottery as lottery_service

router = APIRouter(prefix="/lottery", tags=["幸运抽奖"])


@router.get("/overview")
def lottery_overview(
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return lottery_service.list_overview(session, actor.merchant_id)


@router.put("/config")
def update_lottery_config(
    payload: LotteryConfigUpdateIn,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    fields = payload.model_fields_set
    return lottery_service.update_config(
        session,
        actor,
        enabled=payload.enabled if "enabled" in fields else None,
        min_games=payload.min_games if "min_games" in fields else None,
        max_draws_per_day=payload.max_draws_per_day,
        update_max_draws_per_day="max_draws_per_day" in fields,
        reset_hour=payload.reset_hour if "reset_hour" in fields else None,
        reward_operator_id=payload.reward_operator_id,
        update_reward_operator="reward_operator_id" in fields,
        show_probability=payload.show_probability if "show_probability" in fields else None,
        show_winners=payload.show_winners if "show_winners" in fields else None,
        ip=client_ip(request),
    )


@router.put("/prizes")
def update_lottery_prizes(
    payload: LotteryPrizesUpdateIn,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    slots = lottery_service.save_prizes(
        session,
        actor,
        [item.model_dump() for item in payload.prizes],
        ip=client_ip(request),
    )
    return {"prizes": slots}


@router.get("/draws")
def lottery_draws(
    lottery_day: str | None = Query(default=None, max_length=16),
    status: str | None = Query(default=None, max_length=16),
    prize_type: str | None = Query(default=None, max_length=16),
    q: str = Query(default="", max_length=64),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return lottery_service.list_draws(
        session,
        actor.merchant_id,
        lottery_day=lottery_day,
        status=status,
        prize_type=prize_type,
        q=q,
        page=page,
        page_size=page_size,
    )


@router.post("/draws/{draw_id}/redeem")
def redeem_lottery_draw(
    draw_id: int,
    payload: LotteryRedeemIn,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    return lottery_service.redeem_draw(
        session,
        actor,
        draw_id,
        cost_cents=payload.cost_cents,
        note=payload.note,
        ip=client_ip(request),
    )


@router.post("/grants", status_code=201)
def create_lottery_grant(
    payload: LotteryGrantCreateIn,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    return lottery_service.create_grant(
        session,
        actor,
        player_id=payload.player_id,
        count=payload.count,
        note=payload.note,
        ip=client_ip(request),
    )


@router.get("/grants")
def list_lottery_grants(
    q: str = Query(default="", max_length=64),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return lottery_service.list_grants(
        session,
        actor.merchant_id,
        q=q,
        page=page,
        page_size=page_size,
    )

"""发工资接口：预览、绑定工资账户、批量发放、整批撤销、发放记录。全部仅门店管理员可用。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from app.deps import (
    Actor,
    get_read_db,
    get_write_db,
    require_admin,
    require_salary_payer,
)
from app.schemas import SalaryBindIn, SalaryPayIn, SalaryQuickLinkIn, SalaryVoidIn
from app.services import salary as salary_service

router = APIRouter(prefix="/salary", tags=["发工资"])


@router.get("/preview")
def preview(
    date_from: str | None = Query(default=None, max_length=25),
    date_to: str | None = Query(default=None, max_length=25),
    actor: Actor = Depends(require_salary_payer),
    session: Session = Depends(get_read_db),
) -> dict:
    return salary_service.preview(session, actor.merchant_id, date_from, date_to)


@router.get("/next-window")
def next_window(
    actor: Actor = Depends(require_salary_payer),
    session: Session = Depends(get_read_db),
) -> dict:
    return salary_service.next_window(session, actor.merchant_id)


@router.post("/bind")
def bind(
    payload: SalaryBindIn,
    actor: Actor = Depends(require_salary_payer),
    session: Session = Depends(get_write_db),
) -> dict:
    return salary_service.bind(
        session,
        actor,
        payload.user_id,
        payload.player_id,
        pay_method=payload.pay_method,
    )


@router.post("/pay", status_code=201)
def pay(
    payload: SalaryPayIn,
    actor: Actor = Depends(require_salary_payer),
    session: Session = Depends(get_write_db),
) -> dict:
    return salary_service.pay(
        session, actor, payload.date_from, payload.date_to, payload.user_ids, payload.note
    )


@router.get("/records")
def records(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    status: str = Query(default="all", pattern="^(all|live|voided)$"),
    user_id: int | None = Query(default=None, ge=1),
    date_from: str | None = Query(default=None, max_length=25),
    date_to: str | None = Query(default=None, max_length=25),
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_read_db),
) -> dict:
    return salary_service.list_records(
        session,
        actor.merchant_id,
        page=page,
        page_size=page_size,
        status=status,
        user_id=user_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.post("/void", status_code=201)
def void(
    payload: SalaryVoidIn,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    return salary_service.void_batch(session, actor, payload.batch_id, payload.note)


@router.get("/quick-link")
def get_quick_link(
    actor: Actor = Depends(require_salary_payer),
    session: Session = Depends(get_read_db),
) -> dict:
    return salary_service.get_quick_link(session, actor)


@router.post("/quick-link")
def ensure_quick_link(
    payload: SalaryQuickLinkIn,
    actor: Actor = Depends(require_salary_payer),
    session: Session = Depends(get_write_db),
) -> dict:
    return salary_service.ensure_quick_link(session, actor, reset=payload.reset)


@router.get("/quick/bootstrap")
def quick_bootstrap(
    date_from: str | None = Query(default=None, max_length=25),
    date_to: str | None = Query(default=None, max_length=25),
    token: str | None = Header(default=None, alias="X-Salary-Token"),
    session: Session = Depends(get_read_db),
) -> dict:
    return salary_service.quick_bootstrap(session, token, date_from, date_to)


@router.post("/quick/pay", status_code=201)
def quick_pay(
    payload: SalaryPayIn,
    token: str | None = Header(default=None, alias="X-Salary-Token"),
    session: Session = Depends(get_write_db),
) -> dict:
    return salary_service.quick_pay(
        session, token, payload.date_from, payload.date_to, payload.user_ids, payload.note
    )


@router.get("/quick/players")
def quick_players(
    keyword: str = "",
    limit: int = Query(default=20, ge=1, le=50),
    token: str | None = Header(default=None, alias="X-Salary-Token"),
    session: Session = Depends(get_read_db),
) -> list[dict]:
    return salary_service.quick_player_options(
        session, token, keyword=keyword, limit=limit
    )


@router.post("/quick/bind")
def quick_bind(
    payload: SalaryBindIn,
    token: str | None = Header(default=None, alias="X-Salary-Token"),
    session: Session = Depends(get_write_db),
) -> dict:
    return salary_service.quick_bind(
        session,
        token,
        payload.user_id,
        payload.player_id,
        pay_method=payload.pay_method,
    )

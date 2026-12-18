"""记账清包工作台房间路由：店内管理员与店员均可查看和调整房间玩家，全店实时共享。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.deps import Actor, client_ip, get_current_user, get_write_db
from app.schemas import WorkbenchTableCreateIn, WorkbenchTableUpdateIn
from app.services import workbench as workbench_service

router = APIRouter(prefix="/workbench", tags=["记账工作台"])


@router.get("/tables")
def list_tables(
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> list[dict]:
    return workbench_service.list_tables(session, actor.merchant_id)


@router.post("/tables", status_code=201)
def create_table(
    payload: WorkbenchTableCreateIn,
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return workbench_service.create_table(
        session, actor, name=payload.name, ip=client_ip(request)
    )


@router.patch("/tables/{table_id}")
def update_table(
    table_id: int,
    payload: WorkbenchTableUpdateIn,
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return workbench_service.update_table(
        session,
        actor,
        table_id,
        name=payload.name,
        player_ids=payload.player_ids,
        ip=client_ip(request),
    )


@router.delete("/tables/{table_id}")
def delete_table(
    table_id: int,
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return workbench_service.delete_table(
        session, actor, table_id, ip=client_ip(request)
    )

"""玩家自定义快捷筛选分组接口（按商家 + 个人账号严格隔离）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.deps import Actor, get_current_user, get_read_db, get_write_db
from app.schemas import PlayerGroupCreateIn, PlayerGroupUpdateIn
from app.services import player_groups as group_service

router = APIRouter(prefix="/player-groups", tags=["玩家分组"])


@router.get("")
def list_groups(
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> list[dict]:
    return group_service.list_groups(session, actor)


@router.post("", status_code=201)
def create_group(
    payload: PlayerGroupCreateIn,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return group_service.create_group(
        session, actor, name=payload.name, player_ids=payload.player_ids
    )


@router.patch("/{group_id}")
def update_group(
    group_id: int,
    payload: PlayerGroupUpdateIn,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    fields = payload.model_fields_set
    return group_service.update_group(
        session,
        actor,
        group_id,
        name=payload.name if "name" in fields else None,
        player_ids=payload.player_ids if "player_ids" in fields else None,
    )


@router.delete("/{group_id}", status_code=204)
def delete_group(
    group_id: int,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> Response:
    group_service.delete_group(session, actor, group_id)
    return Response(status_code=204)


@router.post("/{group_id}/members/{player_id}")
def add_member(
    group_id: int,
    player_id: int,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return group_service.add_member(session, actor, group_id, player_id)


@router.delete("/{group_id}/members/{player_id}")
def remove_member(
    group_id: int,
    player_id: int,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    return group_service.remove_member(session, actor, group_id, player_id)

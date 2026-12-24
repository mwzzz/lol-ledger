"""按账号独立的玩家自定义快捷筛选分组服务（严格按 merchant_id + owner_user_id 隔离）。"""

from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.deps import Actor
from app.errors import AppError, NotFoundError
from app.models import Player, PlayerGroup, PlayerGroupMember
from app.timeutil import now_text

MAX_GROUPS_PER_USER = 20
MAX_GROUP_NAME_LEN = 20


def _clean_group_name(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        raise AppError("分组名称不能为空")
    if len(text) > MAX_GROUP_NAME_LEN:
        raise AppError(f"分组名称不能超过 {MAX_GROUP_NAME_LEN} 个字")
    return text


def _get_owned_group(session: Session, actor: Actor, group_id: int) -> PlayerGroup:
    group = session.get(PlayerGroup, int(group_id))
    if (
        group is None
        or int(group.merchant_id) != int(actor.merchant_id)
        or int(group.owner_user_id) != int(actor.id)
    ):
        raise NotFoundError("找不到这个分组")
    return group


def _valid_player_ids(
    session: Session, merchant_id: int, raw_ids: list[int]
) -> list[int]:
    unique = list(dict.fromkeys(int(x) for x in raw_ids if int(x) > 0))
    if not unique:
        return []
    found = set(
        session.scalars(
            select(Player.id).where(
                Player.merchant_id == merchant_id,
                Player.deleted_at.is_(None),
                Player.id.in_(unique),
            )
        ).all()
    )
    return [pid for pid in unique if pid in found]


def _serialize_groups(
    session: Session, merchant_id: int, groups: list[PlayerGroup]
) -> list[dict]:
    if not groups:
        return []
    group_ids = [int(g.id) for g in groups]
    rows = session.execute(
        select(
            PlayerGroupMember.group_id,
            Player.id,
            Player.game_id,
            Player.account,
        )
        .join(Player, Player.id == PlayerGroupMember.player_id)
        .where(
            PlayerGroupMember.group_id.in_(group_ids),
            Player.merchant_id == merchant_id,
            Player.deleted_at.is_(None),
        )
        .order_by(PlayerGroupMember.id.asc())
    ).all()
    members_map: dict[int, list[dict]] = {gid: [] for gid in group_ids}
    for gid, pid, game_id, account in rows:
        members_map.setdefault(int(gid), []).append(
            {"id": int(pid), "game_id": game_id, "account": account or ""}
        )
    result = []
    for g in groups:
        members = members_map.get(int(g.id), [])
        result.append(
            {
                "id": int(g.id),
                "name": g.name,
                "sort_order": int(g.sort_order),
                "player_ids": [m["id"] for m in members],
                "players": members,
                "count": len(members),
                "created_at": g.created_at,
                "updated_at": g.updated_at,
            }
        )
    return result


def list_groups(session: Session, actor: Actor) -> list[dict]:
    groups = list(
        session.scalars(
            select(PlayerGroup)
            .where(
                PlayerGroup.merchant_id == actor.merchant_id,
                PlayerGroup.owner_user_id == actor.id,
            )
            .order_by(PlayerGroup.sort_order.asc(), PlayerGroup.id.asc())
        )
    )
    return _serialize_groups(session, actor.merchant_id, groups)


def group_player_ids(session: Session, actor: Actor, group_id: int) -> list[int]:
    """返回本人某分组下的有效玩家 ID 列表；用于 GET /players?group_id= 筛选。"""
    group = _get_owned_group(session, actor, group_id)
    ids = list(
        session.scalars(
            select(PlayerGroupMember.player_id)
            .join(Player, Player.id == PlayerGroupMember.player_id)
            .where(
                PlayerGroupMember.group_id == group.id,
                Player.merchant_id == actor.merchant_id,
                Player.deleted_at.is_(None),
            )
        ).all()
    )
    return [int(x) for x in ids]


def create_group(
    session: Session,
    actor: Actor,
    *,
    name: str,
    player_ids: list[int] | None = None,
) -> dict:
    clean_name = _clean_group_name(name)
    current_count = int(
        session.scalar(
            select(func.count())
            .select_from(PlayerGroup)
            .where(
                PlayerGroup.merchant_id == actor.merchant_id,
                PlayerGroup.owner_user_id == actor.id,
            )
        )
        or 0
    )
    if current_count >= MAX_GROUPS_PER_USER:
        raise AppError(f"每个账号最多创建 {MAX_GROUPS_PER_USER} 个自定义分组")

    dup = session.scalar(
        select(PlayerGroup.id).where(
            PlayerGroup.merchant_id == actor.merchant_id,
            PlayerGroup.owner_user_id == actor.id,
            PlayerGroup.name == clean_name,
        )
    )
    if dup is not None:
        raise AppError("已有同名分组，请换一个名称")

    max_order = int(
        session.scalar(
            select(func.coalesce(func.max(PlayerGroup.sort_order), -1)).where(
                PlayerGroup.merchant_id == actor.merchant_id,
                PlayerGroup.owner_user_id == actor.id,
            )
        )
        or -1
    )
    stamp = now_text()
    group = PlayerGroup(
        merchant_id=actor.merchant_id,
        owner_user_id=actor.id,
        name=clean_name,
        sort_order=max_order + 1,
        created_at=stamp,
        updated_at=stamp,
    )
    session.add(group)
    session.flush()

    valid_ids = _valid_player_ids(session, actor.merchant_id, player_ids or [])
    for pid in valid_ids:
        session.add(
            PlayerGroupMember(
                group_id=int(group.id),
                player_id=pid,
                created_at=stamp,
            )
        )
    session.flush()
    return _serialize_groups(session, actor.merchant_id, [group])[0]


def update_group(
    session: Session,
    actor: Actor,
    group_id: int,
    *,
    name: str | None = None,
    player_ids: list[int] | None = None,
) -> dict:
    group = _get_owned_group(session, actor, group_id)
    stamp = now_text()

    if name is not None:
        clean_name = _clean_group_name(name)
        if clean_name != group.name:
            dup = session.scalar(
                select(PlayerGroup.id).where(
                    PlayerGroup.merchant_id == actor.merchant_id,
                    PlayerGroup.owner_user_id == actor.id,
                    PlayerGroup.name == clean_name,
                    PlayerGroup.id != group.id,
                )
            )
            if dup is not None:
                raise AppError("已有同名分组，请换一个名称")
            group.name = clean_name

    if player_ids is not None:
        valid_ids = _valid_player_ids(session, actor.merchant_id, player_ids)
        session.execute(
            delete(PlayerGroupMember).where(PlayerGroupMember.group_id == group.id)
        )
        for pid in valid_ids:
            session.add(
                PlayerGroupMember(
                    group_id=int(group.id),
                    player_id=pid,
                    created_at=stamp,
                )
            )

    group.updated_at = stamp
    session.flush()
    return _serialize_groups(session, actor.merchant_id, [group])[0]


def delete_group(session: Session, actor: Actor, group_id: int) -> None:
    group = _get_owned_group(session, actor, group_id)
    session.delete(group)
    session.flush()


def add_member(
    session: Session, actor: Actor, group_id: int, player_id: int
) -> dict:
    group = _get_owned_group(session, actor, group_id)
    valid_ids = _valid_player_ids(session, actor.merchant_id, [player_id])
    if not valid_ids:
        raise NotFoundError("找不到这个玩家")
    pid = valid_ids[0]
    exists = session.scalar(
        select(PlayerGroupMember.id).where(
            PlayerGroupMember.group_id == group.id,
            PlayerGroupMember.player_id == pid,
        )
    )
    if exists is None:
        stamp = now_text()
        session.add(
            PlayerGroupMember(
                group_id=int(group.id),
                player_id=pid,
                created_at=stamp,
            )
        )
        group.updated_at = stamp
        session.flush()
    return _serialize_groups(session, actor.merchant_id, [group])[0]


def remove_member(
    session: Session, actor: Actor, group_id: int, player_id: int
) -> dict:
    group = _get_owned_group(session, actor, group_id)
    session.execute(
        delete(PlayerGroupMember).where(
            PlayerGroupMember.group_id == group.id,
            PlayerGroupMember.player_id == int(player_id),
        )
    )
    group.updated_at = now_text()
    session.flush()
    return _serialize_groups(session, actor.merchant_id, [group])[0]

"""记账清包工作台房间：按商家隔离、全店实时共享，增删改房内玩家绝不影响玩家库。"""

from __future__ import annotations

import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.deps import Actor
from app.errors import AppError
from app.models import Player, WorkbenchTable
from app.scope import scoped_get
from app.services import options
from app.services.ai_matching import base_name
from app.services.audit import write_audit
from app.services.tool_lists import tea_free_name_keys
from app.timeutil import now_text

MAX_TABLES = 20
MAX_PLAYERS_PER_TABLE = 10


def _parse_ids(raw: str | None) -> list[int]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    seen: set[int] = set()
    result: list[int] = []
    for item in data:
        try:
            pid = int(item)
        except (TypeError, ValueError):
            continue
        if pid > 0 and pid not in seen:
            seen.add(pid)
            result.append(pid)
    return result[:MAX_PLAYERS_PER_TABLE]


def _dump_ids(ids: list[int]) -> str:
    return json.dumps(ids, separators=(",", ":"))


def _serialize_tables(session: Session, merchant_id: int) -> list[dict]:
    tables = list(
        session.scalars(
            select(WorkbenchTable)
            .where(WorkbenchTable.merchant_id == merchant_id)
            .order_by(WorkbenchTable.sort_order.asc(), WorkbenchTable.id.asc())
        )
    )
    if not tables:
        return []

    raw_lists = {int(t.id): _parse_ids(t.player_ids) for t in tables}
    all_pids = {pid for ids in raw_lists.values() for pid in ids}
    players_map: dict[int, Player] = {}
    if all_pids:
        for p in session.scalars(
            select(Player).where(
                Player.merchant_id == merchant_id,
                Player.id.in_(all_pids),
                Player.deleted_at.is_(None),
                Player.is_blacklisted.is_(False),
            )
        ):
            players_map[int(p.id)] = p

    tea_free = tea_free_name_keys(session, merchant_id)
    default_tea = options.last_tea_cents(session, merchant_id)

    result: list[dict] = []
    for t in tables:
        pids = raw_lists[int(t.id)]
        player_items: list[dict] = []
        valid_pids: list[int] = []
        for pid in pids:
            player = players_map.get(pid)
            if player is None:
                continue
            valid_pids.append(pid)
            is_exempt = base_name(player.game_id) in tea_free
            custom_tea = (
                int(player.custom_tea_cents)
                if player.custom_tea_cents is not None
                else None
            )
            effective_tea = 0 if is_exempt else (custom_tea if custom_tea is not None else default_tea)
            deposit = int(player.deposit_cents)
            bonus = int(player.bonus_cents)
            player_items.append(
                {
                    "id": int(player.id),
                    "game_id": player.game_id,
                    "account": player.account,
                    "deposit_cents": deposit,
                    "bonus_cents": bonus,
                    "balance_cents": deposit + bonus,
                    "custom_tea_cents": custom_tea,
                    "tea_free": is_exempt,
                    "effective_tea_cents": effective_tea,
                }
            )
        result.append(
            {
                "id": int(t.id),
                "name": t.name,
                "sort_order": int(t.sort_order),
                "player_ids": valid_pids,
                "players": player_items,
                "updated_at": t.updated_at,
            }
        )
    return result


def list_tables(session: Session, merchant_id: int) -> list[dict]:
    """查询本店工作台房间；尚未建过房间时自动初始化 1 个「1 号房」（只落在本商家内）。"""
    existing = session.scalar(
        select(func.count())
        .select_from(WorkbenchTable)
        .where(WorkbenchTable.merchant_id == merchant_id)
    )
    if not existing:
        stamp = now_text()
        session.add(
            WorkbenchTable(
                merchant_id=merchant_id,
                name="1 号房",
                sort_order=0,
                player_ids="[]",
                updated_by=None,
                created_at=stamp,
                updated_at=stamp,
            )
        )
        session.flush()
    return _serialize_tables(session, merchant_id)


def create_table(
    session: Session, actor: Actor, *, name: str = "", ip: str = ""
) -> dict:
    merchant_id = actor.merchant_id
    count = int(
        session.scalar(
            select(func.count())
            .select_from(WorkbenchTable)
            .where(WorkbenchTable.merchant_id == merchant_id)
        )
        or 0
    )
    if count >= MAX_TABLES:
        raise AppError(f"工作台最多保留 {MAX_TABLES} 个房间")

    max_order = session.scalar(
        select(func.max(WorkbenchTable.sort_order)).where(
            WorkbenchTable.merchant_id == merchant_id
        )
    )
    next_order = 0 if max_order is None else int(max_order) + 1
    clean_name = (name or "").strip()[:40] or f"{count + 1} 号房"
    stamp = now_text()
    row = WorkbenchTable(
        merchant_id=merchant_id,
        name=clean_name,
        sort_order=next_order,
        player_ids="[]",
        updated_by=actor.id,
        created_at=stamp,
        updated_at=stamp,
    )
    session.add(row)
    session.flush()
    write_audit(
        session,
        merchant_id=merchant_id,
        user_id=actor.id,
        action="workbench_table_create",
        target_type="workbench_table",
        target_id=int(row.id),
        detail=f"新增工作台房间：{clean_name}",
        ip=ip,
    )
    items = _serialize_tables(session, merchant_id)
    return next(t for t in items if t["id"] == int(row.id))


def update_table(
    session: Session,
    actor: Actor,
    table_id: int,
    *,
    name: str | None = None,
    player_ids: list[int] | None = None,
    ip: str = "",
) -> dict:
    merchant_id = actor.merchant_id
    row = scoped_get(session, WorkbenchTable, table_id, merchant_id, "找不到这个房间")
    changes: list[str] = []

    if name is not None:
        cleaned = name.strip()[:40]
        if not cleaned:
            raise AppError("房间名不能为空")
        if cleaned != row.name:
            changes.append(f"改名 {row.name} → {cleaned}")
            row.name = cleaned

    if player_ids is not None:
        seen: set[int] = set()
        unique_ids: list[int] = []
        for raw in player_ids:
            try:
                pid = int(raw)
            except (TypeError, ValueError) as exc:
                raise AppError("玩家参数不正确") from exc
            if pid <= 0:
                raise AppError("玩家参数不正确")
            if pid not in seen:
                seen.add(pid)
                unique_ids.append(pid)
        if len(unique_ids) > MAX_PLAYERS_PER_TABLE:
            raise AppError(f"每个房间最多放 {MAX_PLAYERS_PER_TABLE} 位玩家")
        if unique_ids:
            valid_rows = {
                int(p.id): p
                for p in session.scalars(
                    select(Player).where(
                        Player.merchant_id == merchant_id,
                        Player.id.in_(unique_ids),
                        Player.deleted_at.is_(None),
                    )
                )
            }
            if len(valid_rows) != len(unique_ids):
                raise AppError("包含不存在或已删除的玩家")
            blocked = [p.game_id for p in valid_rows.values() if p.is_blacklisted]
            if blocked:
                raise AppError("黑名单玩家不能加入工作台：" + "、".join(blocked))
        row.player_ids = _dump_ids(unique_ids)
        changes.append(f"更新成员（{len(unique_ids)}人）")

    row.updated_by = actor.id
    row.updated_at = now_text()
    session.flush()
    if changes:
        write_audit(
            session,
            merchant_id=merchant_id,
            user_id=actor.id,
            action="workbench_table_update",
            target_type="workbench_table",
            target_id=int(row.id),
            detail="；".join(changes)[:200],
            ip=ip,
        )
    items = _serialize_tables(session, merchant_id)
    return next(t for t in items if t["id"] == int(row.id))


def delete_table(
    session: Session, actor: Actor, table_id: int, *, ip: str = ""
) -> dict:
    merchant_id = actor.merchant_id
    row = scoped_get(session, WorkbenchTable, table_id, merchant_id, "找不到这个房间")
    label = row.name
    session.delete(row)
    session.flush()
    write_audit(
        session,
        merchant_id=merchant_id,
        user_id=actor.id,
        action="workbench_table_delete",
        target_type="workbench_table",
        target_id=table_id,
        detail=f"删除工作台房间：{label}",
        ip=ip,
    )
    return {"ok": True}

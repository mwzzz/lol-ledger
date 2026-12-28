"""小工具「报名名单」：多商家隔离、同店共享的可编辑报名表，支持自定义列与排序落库。"""

from __future__ import annotations

import json
import re
import secrets
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import db as dbmod
from app.defaults import DEFAULT_ROSTER_TITLE
from app.deps import Actor
from app.errors import AppError, NotFoundError
from app.models import Merchant, RosterConfig, RosterEntry, User
from app.serializers import user_brief
from app.services.audit import write_audit
from app.services.channel_finance import _detect_image_type
from app.timeutil import now_text

MAX_ENTRIES = 500
MAX_EXTRA_COLUMNS = 15
MAX_CELL_LEN = 120
MAX_POSTER_BYTES = 8 * 1024 * 1024  # 8 MB（nginx 限制 10 MB）
_POSTER_EXT_MIME: dict[str, str] = {
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
RESERVED_COLUMN_LABELS = {"序号", "游戏 id", "游戏id", "段位", "位置", "操作人", "操作"}

_LP_RE = re.compile(r"(\d+)\s*分")
_NUM_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_NUM_UNIT_RE = re.compile(r"^([+-]?\d+(?:\.\d+)?)\s*(?:分|pt|pts|分值)?$", re.IGNORECASE)


def _parse_columns(raw: str | None) -> list[dict[str, str]]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    result: list[dict[str, str]] = []
    for item in data:
        if isinstance(item, dict):
            key = str(item.get("key") or "").strip()
            label = str(item.get("label") or "").strip()
            if key and label:
                result.append({"key": key, "label": label})
    return result


def _parse_extra_values(raw: str | None) -> dict[str, str]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): str(v) for k, v in data.items() if v is not None}


def _dump_json(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _clean_text(value: str | None, limit: int, field: str) -> str:
    text = (value or "").strip()
    if len(text) > limit:
        raise AppError(f"{field}不能超过 {limit} 个字")
    return text


def _clean_required(value: str | None, limit: int, field: str) -> str:
    text = _clean_text(value, limit, field)
    if not text:
        raise AppError(f"{field}不能为空")
    return text


def _entry_row(
    row: RosterEntry,
    valid_keys: set[str],
    *,
    users_map: dict[int, User] | None = None,
    include_operator: bool = True,
) -> dict:
    raw_extra = _parse_extra_values(row.extra_values)
    extra = {k: raw_extra.get(k, "") for k in valid_keys}
    data: dict = {
        "id": row.id,
        "sort_order": row.sort_order,
        "game_id": row.game_id,
        "rank_text": row.rank_text,
        "role_text": row.role_text,
        "extra_values": extra,
        "updated_at": row.updated_at,
    }
    if include_operator:
        creator = (
            users_map.get(int(row.created_by))
            if (users_map is not None and row.created_by is not None)
            else None
        )
        editor = (
            users_map.get(int(row.updated_by))
            if (users_map is not None and row.updated_by is not None)
            else None
        )
        data["operator"] = user_brief(creator)
        data["updated_by"] = user_brief(editor)
    return data


def _ensure_config(session: Session, merchant_id: int) -> RosterConfig:
    cfg = session.get(RosterConfig, merchant_id)
    if cfg is None:
        cfg = RosterConfig(
            merchant_id=merchant_id,
            title=DEFAULT_ROSTER_TITLE,
            extra_columns="[]",
            updated_at=now_text(),
        )
        session.add(cfg)
        session.flush()
    return cfg


def poster_root() -> Path:
    """赛事海报文件目录（与数据库同目录，不随代码发布被覆盖）。"""
    return dbmod.current_path().resolve().parent / "roster_posters"


def _find_poster_file(merchant_id: int) -> tuple[Path, str] | None:
    root = poster_root()
    if not root.is_dir():
        return None
    for ext, mime in _POSTER_EXT_MIME.items():
        candidate = root / f"merchant_{merchant_id}{ext}"
        if candidate.is_file():
            return candidate, mime
    return None


def _poster_meta(merchant_id: int) -> tuple[bool, str]:
    found = _find_poster_file(merchant_id)
    if found is None:
        return False, ""
    return True, str(int(found[0].stat().st_mtime * 1000))


def get_roster(
    session: Session, merchant_id: int, *, include_operator: bool = True
) -> dict:
    cfg = session.get(RosterConfig, merchant_id)
    title = cfg.title if cfg is not None else DEFAULT_ROSTER_TITLE
    columns = _parse_columns(cfg.extra_columns if cfg is not None else "[]")
    valid_keys = {c["key"] for c in columns}
    rows = session.scalars(
        select(RosterEntry)
        .where(RosterEntry.merchant_id == merchant_id)
        .order_by(RosterEntry.sort_order, RosterEntry.id)
    ).all()
    users_map: dict[int, User] = {}
    if include_operator and rows:
        user_ids = {
            int(uid)
            for row in rows
            for uid in (row.created_by, row.updated_by)
            if uid is not None
        }
        if user_ids:
            users_map = {
                int(u.id): u
                for u in session.scalars(select(User).where(User.id.in_(user_ids)))
            }
    has_poster, poster_ver = _poster_meta(merchant_id)
    return {
        "title": title,
        "extra_columns": columns,
        "entries": [
            _entry_row(
                row,
                valid_keys,
                users_map=users_map,
                include_operator=include_operator,
            )
            for row in rows
        ],
        "has_poster": has_poster,
        "poster_version": poster_ver,
    }


def update_title(session: Session, actor: Actor, title: str, *, ip: str = "") -> dict:
    cleaned = _clean_required(title, 64, "名单标题")
    cfg = _ensure_config(session, actor.merchant_id)
    old = cfg.title
    cfg.title = cleaned
    cfg.updated_at = now_text()
    session.flush()
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="roster_title_update",
        target_type="roster_config",
        target_id=actor.merchant_id,
        detail=f"报名名单标题：{old} → {cleaned}",
        ip=ip,
    )
    return get_roster(session, actor.merchant_id)


def _validate_column_label(
    label: str, existing: list[dict[str, str]], *, ignore_key: str | None = None
) -> str:
    cleaned = _clean_required(label, 32, "列名")
    if cleaned.lower() in RESERVED_COLUMN_LABELS:
        raise AppError("不能与内置列名重复")
    for col in existing:
        if col["key"] != ignore_key and col["label"].lower() == cleaned.lower():
            raise AppError(f"列「{cleaned}」已经存在了")
    return cleaned


def add_column(session: Session, actor: Actor, label: str, *, ip: str = "") -> dict:
    cfg = _ensure_config(session, actor.merchant_id)
    columns = _parse_columns(cfg.extra_columns)
    if len(columns) >= MAX_EXTRA_COLUMNS:
        raise AppError(f"最多新增 {MAX_EXTRA_COLUMNS} 个自定义列")
    cleaned = _validate_column_label(label, columns)
    existing_keys = {c["key"] for c in columns}
    key = f"col_{secrets.token_hex(4)}"
    while key in existing_keys:
        key = f"col_{secrets.token_hex(4)}"
    columns.append({"key": key, "label": cleaned})
    cfg.extra_columns = _dump_json(columns)
    cfg.updated_at = now_text()
    session.flush()
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="roster_column_add",
        target_type="roster_config",
        target_id=key,
        detail=f"报名名单新增列：{cleaned}",
        ip=ip,
    )
    return get_roster(session, actor.merchant_id)


def rename_column(
    session: Session, actor: Actor, col_key: str, label: str, *, ip: str = ""
) -> dict:
    cfg = _ensure_config(session, actor.merchant_id)
    columns = _parse_columns(cfg.extra_columns)
    target = next((c for c in columns if c["key"] == col_key), None)
    if target is None:
        raise NotFoundError("找不到这个自定义列")
    cleaned = _validate_column_label(label, columns, ignore_key=col_key)
    old = target["label"]
    target["label"] = cleaned
    cfg.extra_columns = _dump_json(columns)
    cfg.updated_at = now_text()
    session.flush()
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="roster_column_rename",
        target_type="roster_config",
        target_id=col_key,
        detail=f"报名名单列改名：{old} → {cleaned}",
        ip=ip,
    )
    return get_roster(session, actor.merchant_id)


def delete_column(
    session: Session, actor: Actor, col_key: str, *, ip: str = ""
) -> dict:
    cfg = _ensure_config(session, actor.merchant_id)
    columns = _parse_columns(cfg.extra_columns)
    target = next((c for c in columns if c["key"] == col_key), None)
    if target is None:
        raise NotFoundError("找不到这个自定义列")
    removed_label = target["label"]
    columns = [c for c in columns if c["key"] != col_key]
    stamp = now_text()
    cfg.extra_columns = _dump_json(columns)
    cfg.updated_at = stamp

    rows = session.scalars(
        select(RosterEntry).where(RosterEntry.merchant_id == actor.merchant_id)
    ).all()
    for row in rows:
        extra = _parse_extra_values(row.extra_values)
        if col_key in extra:
            extra.pop(col_key, None)
            row.extra_values = _dump_json(extra)
            row.updated_at = stamp
    session.flush()
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="roster_column_delete",
        target_type="roster_config",
        target_id=col_key,
        detail=f"报名名单删除列：{removed_label}",
        ip=ip,
    )
    return get_roster(session, actor.merchant_id)


def _get_entry(session: Session, entry_id: int, merchant_id: int) -> RosterEntry:
    row = session.scalar(
        select(RosterEntry).where(
            RosterEntry.id == entry_id, RosterEntry.merchant_id == merchant_id
        )
    )
    if row is None:
        raise NotFoundError("找不到这条报名记录")
    return row


def _sanitize_extra(
    extra_values: dict[str, str] | None, valid_keys: set[str]
) -> dict[str, str]:
    if not extra_values:
        return {}
    result: dict[str, str] = {}
    for k, v in extra_values.items():
        if k not in valid_keys:
            continue
        text = _clean_text(str(v), MAX_CELL_LEN, "单元格内容")
        if text:
            result[k] = text
    return result


def create_entry(
    session: Session,
    actor: Actor,
    *,
    game_id: str = "",
    rank_text: str = "",
    role_text: str = "",
    extra_values: dict[str, str] | None = None,
    ip: str = "",
) -> dict:
    count = int(
        session.scalar(
            select(func.count())
            .select_from(RosterEntry)
            .where(RosterEntry.merchant_id == actor.merchant_id)
        )
        or 0
    )
    if count >= MAX_ENTRIES:
        raise AppError(f"报名名单最多 {MAX_ENTRIES} 行")

    cfg = session.get(RosterConfig, actor.merchant_id)
    columns = _parse_columns(cfg.extra_columns if cfg is not None else "[]")
    valid_keys = {c["key"] for c in columns}

    max_order = session.scalar(
        select(func.max(RosterEntry.sort_order)).where(
            RosterEntry.merchant_id == actor.merchant_id
        )
    )
    next_order = 0 if max_order is None else int(max_order) + 1
    stamp = now_text()
    row = RosterEntry(
        merchant_id=actor.merchant_id,
        sort_order=next_order,
        game_id=_clean_text(game_id, 80, "游戏 ID"),
        rank_text=_clean_text(rank_text, 40, "段位"),
        role_text=_clean_text(role_text, 80, "位置"),
        extra_values=_dump_json(_sanitize_extra(extra_values, valid_keys)),
        created_by=actor.id,
        updated_by=actor.id,
        created_at=stamp,
        updated_at=stamp,
    )
    session.add(row)
    session.flush()
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="roster_entry_create",
        target_type="roster_entry",
        target_id=row.id,
        detail=f"报名名单新增：{row.game_id or '（空行）'}",
        ip=ip,
    )
    actor_user = session.get(User, actor.id)
    users_map = {int(actor_user.id): actor_user} if actor_user is not None else {}
    return _entry_row(row, valid_keys, users_map=users_map)


def update_entry(
    session: Session,
    actor: Actor,
    entry_id: int,
    *,
    game_id: str | None = None,
    rank_text: str | None = None,
    role_text: str | None = None,
    extra_values: dict[str, str] | None = None,
    ip: str = "",
) -> dict:
    row = _get_entry(session, entry_id, actor.merchant_id)
    cfg = session.get(RosterConfig, actor.merchant_id)
    columns = _parse_columns(cfg.extra_columns if cfg is not None else "[]")
    valid_keys = {c["key"] for c in columns}

    if game_id is not None:
        row.game_id = _clean_text(game_id, 80, "游戏 ID")
    if rank_text is not None:
        row.rank_text = _clean_text(rank_text, 40, "段位")
    if role_text is not None:
        row.role_text = _clean_text(role_text, 80, "位置")
    if extra_values is not None:
        merged = _parse_extra_values(row.extra_values)
        for k, v in extra_values.items():
            if k not in valid_keys:
                continue
            text = _clean_text(str(v), MAX_CELL_LEN, "单元格内容")
            if text:
                merged[k] = text
            else:
                merged.pop(k, None)
        merged = {k: v for k, v in merged.items() if k in valid_keys and v}
        row.extra_values = _dump_json(merged)

    row.updated_by = actor.id
    row.updated_at = now_text()
    session.flush()
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="roster_entry_update",
        target_type="roster_entry",
        target_id=row.id,
        detail=f"报名名单更新：{row.game_id or f'#{row.id}'}",
        ip=ip,
    )
    uids = {int(uid) for uid in (row.created_by, row.updated_by) if uid is not None}
    users_map = (
        {int(u.id): u for u in session.scalars(select(User).where(User.id.in_(uids)))}
        if uids
        else {}
    )
    return _entry_row(row, valid_keys, users_map=users_map)


def delete_entry(
    session: Session, actor: Actor, entry_id: int, *, ip: str = ""
) -> dict:
    row = _get_entry(session, entry_id, actor.merchant_id)
    label = row.game_id or f"#{row.id}"
    session.delete(row)
    session.flush()
    remaining = session.scalars(
        select(RosterEntry)
        .where(RosterEntry.merchant_id == actor.merchant_id)
        .order_by(RosterEntry.sort_order, RosterEntry.id)
    ).all()
    for order, item in enumerate(remaining):
        item.sort_order = order
    session.flush()
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="roster_entry_delete",
        target_type="roster_entry",
        target_id=entry_id,
        detail=f"报名名单删除：{label}",
        ip=ip,
    )
    return {"ok": True}


def rank_score(rank_str: str) -> int:
    """与原版极光杯名单一致的段位评分，用于从高到低排序。"""
    s = (
        (rank_str or "")
        .strip()
        .replace("一", "1")
        .replace("二", "2")
        .replace("两", "2")
        .replace("三", "3")
        .replace("四", "4")
    )
    if not s:
        return -1
    if "千分" in s or "王者" in s:
        return 10000
    lp_match = _LP_RE.search(s)
    if lp_match:
        return 5000 + int(lp_match.group(1))
    if "宗师" in s:
        return 5400
    if "大师" in s:
        return 5000
    if "钻" in s:
        if "1" in s:
            return 4400
        if "2-3" in s or "23" in s:
            return 4250
        if "2" in s:
            return 4300
        if "3" in s:
            return 4200
        if "4" in s:
            return 4100
        return 4050
    if "翡翠" in s:
        if "1" in s:
            return 3400
        if "2" in s:
            return 3300
        if "3" in s:
            return 3200
        if "4" in s:
            return 3100
        return 3050
    if "白金" in s or "铂金" in s:
        if "1" in s:
            return 2400
        if "2" in s:
            return 2300
        if "3" in s:
            return 2200
        if "4" in s:
            return 2100
        return 2050
    if "黄金" in s:
        if "1" in s:
            return 1400
        if "2" in s:
            return 1300
        if "3" in s:
            return 1200
        if "4" in s:
            return 1100
        return 1050
    if "白银" in s:
        return 500
    if "青铜" in s:
        return 200
    if "黑铁" in s:
        return 100
    return 0


def _custom_col_sort_key(value: str) -> tuple[int, float, str]:
    """自定义列降序排序键：数值优先（按大小），其次非空文本，最后空值。"""
    text = (value or "").strip()
    if not text:
        return (0, 0.0, "")
    if _NUM_RE.match(text):
        return (2, float(text), "")
    unit_match = _NUM_UNIT_RE.match(text)
    if unit_match:
        return (2, float(unit_match.group(1)), "")
    return (1, 0.0, text.lower())


def sort_entries(
    session: Session, actor: Actor, by: str, *, ip: str = ""
) -> dict:
    key = (by or "").strip()
    cfg = session.get(RosterConfig, actor.merchant_id)
    columns = _parse_columns(cfg.extra_columns if cfg is not None else "[]")
    col_map = {c["key"]: c["label"] for c in columns}

    if key != "rank" and key not in col_map:
        raise AppError("不支持的排序字段")

    rows = list(
        session.scalars(
            select(RosterEntry)
            .where(RosterEntry.merchant_id == actor.merchant_id)
            .order_by(RosterEntry.sort_order, RosterEntry.id)
        )
    )
    if key == "rank":
        rows.sort(key=lambda r: rank_score(r.rank_text), reverse=True)
        label = "段位"
    else:
        rows.sort(
            key=lambda r: _custom_col_sort_key(
                _parse_extra_values(r.extra_values).get(key, "")
            ),
            reverse=True,
        )
        label = col_map[key]

    for order, item in enumerate(rows):
        item.sort_order = order
    session.flush()
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="roster_sort",
        target_type="roster_config",
        target_id=key,
        detail=f"报名名单按「{label}」排序",
        ip=ip,
    )
    return get_roster(session, actor.merchant_id)


def clear_entries(session: Session, actor: Actor, *, ip: str = "") -> dict:
    """清空当前商家报名名单的所有行，保留名单标题与自定义列结构。"""
    result = session.execute(
        delete(RosterEntry).where(RosterEntry.merchant_id == actor.merchant_id)
    )
    deleted = int(result.rowcount or 0)
    cfg = session.get(RosterConfig, actor.merchant_id)
    if cfg is not None:
        cfg.updated_at = now_text()
    session.flush()
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="roster_entries_clear",
        target_type="roster_config",
        target_id=actor.merchant_id,
        detail=f"清空报名名单，共删除 {deleted} 条记录",
        ip=ip,
    )
    return {**get_roster(session, actor.merchant_id), "cleared_count": deleted}


def _resolve_public_merchant(session: Session, merchant_name: str) -> Merchant:
    target_name = (merchant_name or "").strip()
    if not target_name:
        raise NotFoundError("未找到对应的公开报名名单")
    merchant = session.scalar(
        select(Merchant)
        .where(
            Merchant.name == target_name,
            Merchant.is_system == False,  # noqa: E712
            Merchant.status == "active",
            Merchant.deleted_at.is_(None),
        )
        .order_by(Merchant.id)
        .limit(1)
    )
    if merchant is None:
        raise NotFoundError("未找到对应的公开报名名单")
    return merchant


def upload_poster(
    session: Session,
    actor: Actor,
    *,
    file_name: str,
    data: bytes,
    ip: str = "",
) -> dict:
    """上传或替换当前商家的自定义赛事海报。"""
    if not data:
        raise AppError("上传的海报图片为空")
    if len(data) > MAX_POSTER_BYTES:
        raise AppError("赛事海报不能超过 8 MB")
    ext, _ = _detect_image_type(data)
    safe_name = (Path((file_name or "").strip()).name or f"poster{ext}")[:120]

    root = poster_root().resolve()
    root.mkdir(parents=True, exist_ok=True)
    for old_ext in _POSTER_EXT_MIME:
        old_path = root / f"merchant_{actor.merchant_id}{old_ext}"
        if old_path.is_file():
            old_path.unlink(missing_ok=True)

    target = (root / f"merchant_{actor.merchant_id}{ext}").resolve()
    if not target.is_relative_to(root):  # pragma: no cover - 防御性检查
        raise AppError("文件路径无效")
    target.write_bytes(data)

    cfg = _ensure_config(session, actor.merchant_id)
    cfg.updated_at = now_text()
    session.flush()
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="roster_poster_upload",
        target_type="roster_config",
        target_id=actor.merchant_id,
        detail=f"上传赛事海报：{safe_name}（{len(data)} 字节）",
        ip=ip,
    )
    return get_roster(session, actor.merchant_id)


def delete_poster(session: Session, actor: Actor, *, ip: str = "") -> dict:
    """移除当前商家的自定义赛事海报，恢复官网默认海报。"""
    root = poster_root()
    removed = False
    if root.is_dir():
        for ext in _POSTER_EXT_MIME:
            candidate = root / f"merchant_{actor.merchant_id}{ext}"
            if candidate.is_file():
                candidate.unlink(missing_ok=True)
                removed = True
    if removed:
        cfg = session.get(RosterConfig, actor.merchant_id)
        if cfg is not None:
            cfg.updated_at = now_text()
        session.flush()
        write_audit(
            session,
            merchant_id=actor.merchant_id,
            user_id=actor.id,
            action="roster_poster_delete",
            target_type="roster_config",
            target_id=actor.merchant_id,
            detail="移除自定义赛事海报",
            ip=ip,
        )
    return get_roster(session, actor.merchant_id)


def get_poster_file(merchant_id: int) -> tuple[Path, str]:
    found = _find_poster_file(merchant_id)
    if found is None:
        raise NotFoundError("暂未上传自定义赛事海报")
    return found


def get_public_roster(session: Session, merchant_name: str) -> dict:
    """供官网赛事页公开展示的只读报名名单，仅读取指定商家的配置与全部列（不暴露内部操作人）。"""
    merchant = _resolve_public_merchant(session, merchant_name)
    data = get_roster(session, merchant.id, include_operator=False)
    cfg = session.get(RosterConfig, merchant.id)
    timestamps = [
        *(
            [cfg.updated_at]
            if cfg is not None and cfg.updated_at
            else []
        ),
        *(e["updated_at"] for e in data["entries"] if e.get("updated_at")),
    ]
    latest_updated_at = max(timestamps) if timestamps else ""
    has_poster = bool(data["has_poster"])
    poster_url = (
        f"/api/v1/public/roster/poster?v={data['poster_version']}"
        if has_poster
        else None
    )
    return {
        **data,
        "merchant_name": merchant.name,
        "updated_at": latest_updated_at,
        "has_custom_poster": has_poster,
        "poster_url": poster_url,
    }


def get_public_poster_file(session: Session, merchant_name: str) -> tuple[Path, str]:
    merchant = _resolve_public_merchant(session, merchant_name)
    return get_poster_file(merchant.id)

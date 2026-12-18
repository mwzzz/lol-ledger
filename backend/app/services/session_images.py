"""场次战绩图存储、鉴权读取与 30 天自动清理（独立目录，不打进每日备份）。"""

from __future__ import annotations

import logging
from pathlib import Path
import time
from uuid import uuid4

from sqlalchemy.orm import Session

from app import db as dbmod
from app.deps import Actor
from app.errors import AppError, NotFoundError
from app.models import GameSession
from app.scope import scoped_get

logger = logging.getLogger(__name__)

SESSION_IMAGE_RETENTION_DAYS = 30
MAX_SESSION_IMAGE_BYTES = 2 * 1024 * 1024  # 2 MB（前端先压为 WebP ~120KB）


def _detect_image_type(data: bytes) -> tuple[str, str]:
    """用文件头魔数校验真实图片格式，防止伪造后缀或脚本文件落地。"""
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg", "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png", "image/png"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ".gif", "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp", "image/webp"
    raise AppError("仅支持 JPG、PNG、WEBP、GIF 格式的图片")


def session_image_root() -> Path:
    """战绩图目录（与数据库同级的 session_images，不随每日备份打包）。"""
    return dbmod.current_path().resolve().parent / "session_images"


def _resolve_safe(rel_path: str | None) -> Path | None:
    text = (rel_path or "").strip()
    if not text:
        return None
    root = session_image_root().resolve()
    target = (root / text).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        return None
    return target


def image_file_exists(rel_path: str | None) -> bool:
    target = _resolve_safe(rel_path)
    return bool(target is not None and target.is_file())


def save_match_image(
    session: Session,
    actor: Actor,
    session_id: int,
    content: bytes,
) -> dict:
    """首次为清包场次自动留存战绩图；已有图则拒绝替换，保证单据不可篡改。"""
    game = scoped_get(session, GameSession, session_id, actor.merchant_id, "找不到这个场次")
    if game.match_image_path:
        raise AppError("该场次已留存战绩图，不支持替换")
    if not content:
        raise AppError("请上传战绩图文件")
    if len(content) > MAX_SESSION_IMAGE_BYTES:
        raise AppError("战绩图压缩后不能超过 2MB")

    ext, mime = _detect_image_type(content)
    rel_path = f"m{int(actor.merchant_id)}/s{int(game.id)}-{uuid4().hex[:12]}{ext}"
    target = _resolve_safe(rel_path)
    if target is None:
        raise AppError("战绩图保存路径异常")

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)

    game.match_image_path = rel_path
    game.match_image_mime = mime
    session.flush()

    return {
        "session_id": int(game.id),
        "has_match_image": True,
        "match_image_expired": False,
    }


def read_match_image(game: GameSession) -> tuple[bytes, str]:
    """读取场次战绩图二进制及 MIME；无图或已超 30 天被清理时明确报错 404。"""
    if not game.match_image_path:
        raise NotFoundError("该场次没有留存战绩图")
    target = _resolve_safe(game.match_image_path)
    if target is None or not target.is_file():
        raise NotFoundError(
            f"战绩图已超过 {SESSION_IMAGE_RETENTION_DAYS} 天保留期并自动清理"
        )
    mime = game.match_image_mime or "image/webp"
    return target.read_bytes(), mime


def cleanup_expired_images(days: int = SESSION_IMAGE_RETENTION_DAYS) -> int:
    """删除修改时间超过指定天数的战绩图（days <= 0 表示全部清理，用于测试）。"""
    root = session_image_root()
    if not root.exists():
        return 0
    cutoff = time.time() - max(0, int(days)) * 86400
    removed = 0
    for file_path in root.rglob("*"):
        if not file_path.is_file():
            continue
        try:
            if days <= 0 or file_path.stat().st_mtime < cutoff:
                file_path.unlink(missing_ok=True)
                removed += 1
        except OSError:
            logger.warning("清理过期战绩图失败：%s", file_path)
    return removed

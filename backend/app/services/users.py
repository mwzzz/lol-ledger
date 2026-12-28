"""账号：登录、建号、改密、停用。"""

from __future__ import annotations

import re
import threading
import time
from collections import deque

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.deps import Actor
from app.errors import (
    AppError,
    AuthError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    RateLimitError,
)
from app.models import Merchant, User
from app.security import hash_password, validate_password_strength, verify_password
from app.services.audit import write_audit
from app.timeutil import now_text

USERNAME_PATTERN = re.compile(r"^[a-z0-9_.-]{3,32}$")
LOGIN_CODE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,23}$")
RESERVED_LOGIN_CODE = "platform"

FAILURE_WINDOW_SECONDS = 300
FAILURE_LIMIT = 5
_failures: dict[str, deque[float]] = {}
_failures_lock = threading.Lock()


def normalize_username(raw: str) -> str:
    name = (raw or "").strip().lower()
    if not USERNAME_PATTERN.fullmatch(name):
        raise AppError("用户名只能用 3~32 位字母、数字、下划线、点或减号")
    return name


def normalize_login_code(raw: str | None) -> str:
    code = (raw or "").strip().lower()
    if not LOGIN_CODE_PATTERN.fullmatch(code):
        raise AppError("门店编码只能用 2~24 位小写字母、数字或减号，且须以字母或数字开头")
    return code


def merchant_hint_by_code(session: Session, raw_code: str) -> dict:
    """公开查询门店编码对应的名称，仅返回最小信息供专属登录页展示。"""
    code = normalize_login_code(raw_code)
    merchant = session.scalar(
        select(Merchant).where(
            Merchant.login_code == code,
            Merchant.deleted_at.is_(None),
        )
    )
    if merchant is None or merchant.status != "active":
        raise NotFoundError("找不到对应的门店")
    return {
        "code": merchant.login_code,
        "name": merchant.name,
        "is_platform": bool(merchant.is_system),
    }


def _check_rate(username: str) -> None:
    now = time.time()
    with _failures_lock:
        bucket = _failures.get(username)
        if not bucket:
            return
        while bucket and now - bucket[0] > FAILURE_WINDOW_SECONDS:
            bucket.popleft()
        if len(bucket) >= FAILURE_LIMIT:
            raise RateLimitError("登录失败次数过多，请 5 分钟后再试")


def _note_failure(username: str) -> None:
    with _failures_lock:
        _failures.setdefault(username, deque()).append(time.time())


def _clear_failures(username: str) -> None:
    with _failures_lock:
        _failures.pop(username, None)


def active_merchant(session: Session, merchant_id: int) -> Merchant:
    merchant = session.get(Merchant, merchant_id)
    if merchant is None or merchant.deleted_at is not None:
        raise NotFoundError("找不到这个商家")
    if merchant.status != "active":
        raise AppError("商家已停用，请联系管理员")
    return merchant


def get_user_in_merchant(session: Session, user_id: int, merchant_id: int) -> User:
    """按 id + 商家取账号。别家的账号、开发者账号、已删除账号一律当作不存在。"""
    user = session.get(User, user_id)
    if (
        user is None
        or user.merchant_id != merchant_id
        or user.is_superadmin
        or user.deleted_at is not None
    ):
        raise NotFoundError("找不到这个账号")
    return user


def authenticate(
    session: Session,
    username: str,
    password: str,
    ip: str = "",
    *,
    merchant_code: str | None = None,
) -> User:
    name = (username or "").strip().lower()
    code = (merchant_code or "").strip().lower()
    rate_key = f"{code}:{name}" if code else name
    _check_rate(rate_key)

    if code:
        merchant = session.scalar(
            select(Merchant).where(
                Merchant.login_code == code,
                Merchant.deleted_at.is_(None),
            )
        )
        if merchant is None:
            _note_failure(rate_key)
            raise AuthError("门店编码或用户名、密码错误")
        if merchant.status != "active":
            raise AuthError("商家已停用，请联系管理员")
        user = session.scalar(
            select(User).where(
                User.merchant_id == merchant.id,
                User.username == name,
                User.deleted_at.is_(None),
            )
        )
    else:
        candidates = list(
            session.scalars(
                select(User).where(
                    User.username == name,
                    User.deleted_at.is_(None),
                )
            )
        )
        if len(candidates) > 1:
            raise ConflictError(
                "该用户名在多家门店存在，请输入门店编码或使用本店专属登录链接登录",
                code="MERCHANT_REQUIRED",
            )
        user = candidates[0] if candidates else None

    if user is None or not verify_password(password, user.password_hash):
        _note_failure(rate_key)
        raise AuthError("用户名或密码错误")
    if not user.is_active or user.deleted_at is not None:
        raise AuthError("账号已停用")

    merchant = session.get(Merchant, user.merchant_id)
    if merchant is None or merchant.deleted_at is not None:
        raise AuthError("账号所属商家不存在，请联系管理员")
    if merchant.status != "active":
        raise AuthError("商家已停用，请联系管理员")

    stamp = now_text()
    user.last_login_at = stamp
    user.updated_at = stamp
    write_audit(
        session,
        merchant_id=user.merchant_id,
        user_id=user.id,
        action="login",
        target_type="user",
        target_id=user.id,
        detail="登录成功",
        ip=ip,
    )
    _clear_failures(rate_key)
    return user


def _validate_dividend_rate(rate: int | None) -> int | None:
    if rate is None:
        return None
    if isinstance(rate, bool) or not isinstance(rate, int) or rate < 0 or rate > 100:
        raise AppError("分红比例要在 0~100 之间")
    return int(rate)


def user_row(
    user: User,
    merchant: Merchant | None = None,
    *,
    include_special_perms: bool = False,
    include_dividend_rate: bool = False,
) -> dict:
    data = {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name or user.username,
        "role": user.role,
        "is_active": bool(user.is_active),
        "is_superadmin": bool(user.is_superadmin),
        "merchant_id": user.merchant_id,
        "last_login_at": user.last_login_at,
        "created_at": user.created_at,
    }
    if include_special_perms:
        data["can_edit_ledger_operator"] = bool(user.can_edit_ledger_operator)
        data["can_pay_salary"] = bool(user.can_pay_salary)
        data["hide_in_dashboard"] = bool(user.hide_in_dashboard)
    if include_dividend_rate:
        data["dividend_rate_percent"] = (
            int(user.dividend_rate_percent)
            if user.dividend_rate_percent is not None
            else None
        )
    if merchant is not None:
        data["merchant"] = {
            "id": merchant.id,
            "name": merchant.name,
            "login_code": merchant.login_code or "",
        }
    return data


def list_users(session: Session, merchant_id: int) -> list[User]:
    """本店未删除账号。开发者账号不出现在任何门店的账号列表里。"""
    return list(
        session.scalars(
            select(User)
            .where(
                User.merchant_id == merchant_id,
                User.is_superadmin.is_(False),
                User.deleted_at.is_(None),
            )
            .order_by(User.is_active.desc(), User.id.asc())
        )
    )


def create_user(
    session: Session,
    actor: Actor,
    *,
    username: str,
    password: str,
    display_name: str = "",
    role: str = "staff",
    dividend_rate_percent: int | None = None,
    ip: str = "",
) -> User:
    if not actor.is_admin:
        raise ForbiddenError("只有管理员可以开账号")
    merchant = active_merchant(session, actor.merchant_id)
    name = normalize_username(username)
    validate_password_strength(password, name)
    if role not in ("admin", "staff"):
        raise AppError("角色不正确")
    rate = _validate_dividend_rate(dividend_rate_percent)
    exists = session.scalar(
        select(User).where(
            User.merchant_id == merchant.id,
            User.username == name,
            User.deleted_at.is_(None),
        )
    )
    if exists is not None:
        raise AppError("本店已存在该用户名")

    stamp = now_text()
    user = User(
        merchant_id=merchant.id,
        username=name,
        password_hash=hash_password(password),
        display_name=(display_name or "").strip()[:64],
        role=role,
        is_active=True,
        dividend_rate_percent=rate,
        password_changed_at=stamp,
        last_login_at=None,
        created_at=stamp,
        updated_at=stamp,
    )
    session.add(user)
    session.flush()
    write_audit(
        session,
        merchant_id=merchant.id,
        user_id=actor.id,
        action="create_user",
        target_type="user",
        target_id=user.id,
        detail=f"新建账号 {name}（{role}）",
        ip=ip,
    )
    return user


def update_user(
    session: Session,
    actor: Actor,
    user_id: int,
    *,
    display_name: str | None = None,
    role: str | None = None,
    is_active: bool | None = None,
    dividend_rate_percent: int | None = None,
    update_dividend_rate: bool = False,
    ip: str = "",
) -> User:
    if not actor.is_admin:
        raise ForbiddenError("只有管理员可以改账号")
    user = get_user_in_merchant(session, user_id, actor.merchant_id)

    if user.id == actor.id and (
        (role is not None and role != user.role) or (is_active is False)
    ):
        raise AppError("不能改自己的角色或停用自己")
    if role is not None and role not in ("admin", "staff"):
        raise AppError("角色不正确")
    if (role == "staff" or is_active is False) and user.role == "admin" and user.is_active:
        active_admins = session.scalar(
            select(func.count()).select_from(User).where(
                User.merchant_id == actor.merchant_id,
                User.role == "admin",
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
        )
        if int(active_admins or 0) <= 1:
            raise AppError("至少要保留一个启用的管理员")

    rate_detail = ""
    if update_dividend_rate:
        validated_rate = _validate_dividend_rate(dividend_rate_percent)
        if validated_rate != user.dividend_rate_percent:
            user.dividend_rate_percent = validated_rate
            rate_detail = (
                f"（分红比例改为 {validated_rate}%）"
                if validated_rate is not None
                else "（分红比例恢复跟随全店默认）"
            )

    if display_name is not None:
        user.display_name = display_name.strip()[:64]
    if role is not None:
        user.role = role
        if role == "staff":
            user.can_pay_salary = False
    if is_active is not None:
        user.is_active = is_active
    user.updated_at = now_text()
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="update_user",
        target_type="user",
        target_id=user.id,
        detail=f"修改账号 {user.username}{rate_detail}",
        ip=ip,
    )
    return user


def _user_has_references(session: Session, user_id: int) -> bool:
    """动态扫描所有引用 users(id) 的外键列，判断是否能安全物理删除。"""
    tables = [
        row[0]
        for row in session.execute(
            text("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")
        ).all()
    ]
    for table in tables:
        safe_table = table.replace('"', '""')
        fks = session.execute(text(f'PRAGMA foreign_key_list("{safe_table}")')).all()
        for fk in fks:
            # fk: (id, seq, table, from, to, on_update, on_delete, match)
            if fk[2] == "users":
                safe_col = str(fk[3]).replace('"', '""')
                found = session.execute(
                    text(f'SELECT 1 FROM "{safe_table}" WHERE "{safe_col}" = :uid LIMIT 1'),
                    {"uid": user_id},
                ).first()
                if found is not None:
                    return True
    return False


def delete_user(
    session: Session,
    actor: Actor,
    user_id: int,
    ip: str = "",
) -> dict:
    """删除已停用账号：无历史引用则物理删除，有历史引用则软删除归档隐藏并保留历史记录。"""
    if not actor.is_admin:
        raise ForbiddenError("只有管理员可以删除账号")
    user = get_user_in_merchant(session, user_id, actor.merchant_id)
    if user.id == actor.id:
        raise AppError("不能删除自己")
    if user.is_active:
        raise AppError("请先停用该账号后再删除")

    uid = int(user.id)
    uname = user.username
    has_refs = _user_has_references(session, uid)

    if not has_refs:
        write_audit(
            session,
            merchant_id=actor.merchant_id,
            user_id=actor.id,
            action="delete_user",
            target_type="user",
            target_id=uid,
            detail=f"彻底删除已停用账号 {uname}（无历史记录）",
            ip=ip,
        )
        session.delete(user)
        session.flush()
        return {"id": uid, "username": uname, "mode": "deleted"}

    stamp = now_text()
    user.is_active = False
    user.deleted_at = stamp
    user.salary_quick_token = None
    user.updated_at = stamp
    session.flush()
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="delete_user",
        target_type="user",
        target_id=uid,
        detail=f"归档删除已停用账号 {uname}（保留历史流水与操作人记录）",
        ip=ip,
    )
    return {"id": uid, "username": uname, "mode": "archived"}


def reset_password(
    session: Session,
    actor: Actor,
    user_id: int,
    new_password: str,
    ip: str = "",
) -> None:
    if not actor.is_admin:
        raise ForbiddenError("只有管理员可以重置密码")
    user = get_user_in_merchant(session, user_id, actor.merchant_id)
    validate_password_strength(new_password, user.username)
    stamp = now_text()
    user.password_hash = hash_password(new_password)
    user.password_changed_at = stamp
    user.updated_at = stamp
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="reset_password",
        target_type="user",
        target_id=user.id,
        detail=f"重置 {user.username} 的密码",
        ip=ip,
    )


def change_own_password(
    session: Session,
    actor: Actor,
    old_password: str,
    new_password: str,
    ip: str = "",
) -> None:
    user = session.get(User, actor.id)
    if user is None:
        raise AppError("账号不存在")
    if not verify_password(old_password, user.password_hash):
        raise AppError("原密码不正确")
    if old_password == new_password:
        raise AppError("新密码不能和原密码相同")
    validate_password_strength(new_password, user.username)
    stamp = now_text()
    user.password_hash = hash_password(new_password)
    user.password_changed_at = stamp
    user.updated_at = stamp
    write_audit(
        session,
        merchant_id=user.merchant_id,
        user_id=user.id,
        action="change_password",
        target_type="user",
        target_id=user.id,
        detail="修改自己的密码",
        ip=ip,
    )

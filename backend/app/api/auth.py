"""登录、当前用户、改密、登出。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.deps import Actor, client_ip, get_current_user, get_read_db, get_write_db
from app.errors import AppError
from app.models import User
from app.schemas import ChangePasswordIn, LoginIn
from app.security import create_access_token
from app.services import users as user_service
from app.services.audit import write_audit

router = APIRouter(prefix="/auth", tags=["认证"])


@router.get("/merchant-hint")
def merchant_hint(
    code: str = Query(min_length=1, max_length=32),
    session: Session = Depends(get_read_db),
) -> dict:
    """专属登录页展示店名（仅返回编码与名称，不暴露账号/经营数据）。"""
    return user_service.merchant_hint_by_code(session, code)


@router.post("/login")
def login(
    payload: LoginIn,
    request: Request,
    session: Session = Depends(get_write_db),
) -> dict:
    user = user_service.authenticate(
        session,
        payload.username,
        payload.password,
        client_ip(request),
        merchant_code=payload.merchant_code,
    )
    merchant = user_service.active_merchant(session, user.merchant_id)
    token, expires_in = create_access_token(
        user.id, user.role, user.password_hash, remember=payload.remember
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "remember": payload.remember,
        "user": user_service.user_row(user, merchant, include_special_perms=True),
    }


@router.post("/refresh")
def refresh(
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    """滑动续期：仅对勾选了「免登录」的令牌换发新一轮 30 天令牌。"""
    if not actor.remember:
        raise AppError("当前为临时登录，不支持自动续期")
    user = session.get(User, actor.id)
    assert user is not None
    merchant = user_service.active_merchant(session, user.merchant_id)
    token, expires_in = create_access_token(
        user.id, user.role, user.password_hash, remember=True
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "remember": True,
        "user": user_service.user_row(user, merchant, include_special_perms=True),
    }


@router.get("/me")
def me(actor: Actor = Depends(get_current_user)) -> dict:
    return {
        "id": actor.id,
        "username": actor.username,
        "display_name": actor.name,
        "role": actor.role,
        "is_admin": actor.is_admin,
        "is_superadmin": actor.is_superadmin,
        "can_edit_ledger_operator": actor.can_edit_ledger_operator,
        "can_pay_salary": actor.can_pay_salary,
        "merchant_id": actor.merchant_id,
        "merchant": {
            "id": actor.merchant_id,
            "name": actor.merchant_name,
            "login_code": actor.merchant_login_code,
        },
    }


@router.post("/password", status_code=204)
def change_password(
    payload: ChangePasswordIn,
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> None:
    user_service.change_own_password(
        session, actor, payload.old_password, payload.new_password, client_ip(request)
    )


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> None:
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="logout",
        target_type="user",
        target_id=actor.id,
        detail="退出登录",
        ip=client_ip(request),
    )

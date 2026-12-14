"""请求依赖：数据库会话、当前登录用户、管理员校验。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app import db as dbmod
from app.errors import AuthError, ForbiddenError
from app.models import Merchant, Player, User, ZjUser
from app.security import (
    TOKEN_TYPE_PLAYER,
    TOKEN_TYPE_ZJ,
    decode_token,
    password_fingerprint,
)
from app.timeutil import parse_text

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Actor:
    id: int
    username: str
    display_name: str
    role: str
    merchant_id: int
    merchant_name: str
    is_superadmin: bool = False
    can_edit_ledger_operator: bool = False
    can_pay_salary: bool = False
    remember: bool = False

    @property
    def is_admin(self) -> bool:
        """门店管理员。开发者账号虽然 role 也是 admin，但不参与门店经营。"""
        return self.role == "admin" and not self.is_superadmin

    @property
    def name(self) -> str:
        return self.display_name or self.username


@dataclass(frozen=True)
class ZjActor:
    """查战绩账号的当前登录人。与门店账号完全隔离，只有额度概念。"""

    id: int
    username: str
    display_name: str
    quota_total: int
    quota_used: int

    @property
    def name(self) -> str:
        return self.display_name or self.username

    @property
    def quota_remaining(self) -> int:
        return max(self.quota_total - self.quota_used, 0)


@dataclass(frozen=True)
class PlayerActor:
    """玩家端当前登录玩家。与门店账号/查战绩账号完全隔离，只能访问本人账单与本店玩家墙。"""

    id: int
    game_id: str
    merchant_id: int
    merchant_name: str
    is_blacklisted: bool = False


def get_read_db() -> Iterator[Session]:
    with dbmod.read_session() as session:
        yield session


def get_write_db() -> Iterator[Session]:
    """写请求：进入时开 BEGIN IMMEDIATE，正常退出提交，异常回滚。"""
    assert dbmod.WriteSession is not None, "数据库尚未初始化"
    session: Session = dbmod.WriteSession()
    try:
        with session.begin():
            yield session
    finally:
        session.close()


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else ""


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: Session = Depends(get_read_db),
) -> Actor:
    if credentials is None:
        raise AuthError("请先登录")
    payload = decode_token(credentials.credentials)
    # 查战绩与玩家端令牌不能用于记账接口，即使 id 恰好命中 users.id
    if payload.get("typ") in (TOKEN_TYPE_ZJ, TOKEN_TYPE_PLAYER):
        raise AuthError("登录状态无效，请重新登录")
    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise AuthError("登录状态无效，请重新登录") from exc

    user = session.get(User, user_id)
    if user is None:
        raise AuthError("账号不存在，请重新登录")
    if not user.is_active:
        raise AuthError("账号已停用")

    merchant = session.get(Merchant, user.merchant_id)
    if merchant is None:
        raise AuthError("账号所属商家不存在，请联系管理员")
    if merchant.status != "active":
        raise AuthError("商家已停用，请联系管理员")

    issued_at = int(payload.get("iat", 0))
    changed_at = int(parse_text(user.password_changed_at).timestamp())
    if issued_at < changed_at or payload.get("pv") != password_fingerprint(user.password_hash):
        raise AuthError("密码已修改，请重新登录")

    return Actor(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        role=user.role,
        merchant_id=merchant.id,
        merchant_name=merchant.name,
        is_superadmin=bool(user.is_superadmin),
        can_edit_ledger_operator=bool(user.can_edit_ledger_operator),
        can_pay_salary=bool(user.can_pay_salary),
        remember=bool(payload.get("rmb", False)),
    )


def get_current_zj_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: Session = Depends(get_read_db),
) -> ZjActor:
    """查战绩账号鉴权：只认 typ=zj 的令牌，记账令牌一律拒绝。"""
    if credentials is None:
        raise AuthError("请先登录")
    payload = decode_token(credentials.credentials)
    if payload.get("typ") != TOKEN_TYPE_ZJ:
        raise AuthError("登录状态无效，请重新登录")
    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise AuthError("登录状态无效，请重新登录") from exc

    user = session.get(ZjUser, user_id)
    if user is None:
        raise AuthError("账号不存在，请重新登录")
    if not user.is_active:
        raise AuthError("账号已停用，请联系管理员")

    issued_at = int(payload.get("iat", 0))
    changed_at = int(parse_text(user.password_changed_at).timestamp())
    if issued_at < changed_at or payload.get("pv") != password_fingerprint(user.password_hash):
        raise AuthError("密码已修改，请重新登录")

    return ZjActor(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        quota_total=int(user.quota_total),
        quota_used=int(user.quota_used),
    )


def get_current_player(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: Session = Depends(get_read_db),
) -> PlayerActor:
    """玩家端鉴权：只认 typ=player 的令牌，校验玩家未删除、查询码未重置、门店已开启玩家端。"""
    from app.services import options

    if credentials is None:
        raise AuthError("请先使用专属链接或查询码登录")
    payload = decode_token(credentials.credentials)
    if payload.get("typ") != TOKEN_TYPE_PLAYER:
        raise AuthError("登录状态无效，请重新登录")
    try:
        player_id = int(payload["sub"])
        merchant_id = int(payload["mid"])
    except (KeyError, TypeError, ValueError) as exc:
        raise AuthError("登录状态无效，请重新登录") from exc

    player = session.get(Player, player_id)
    if (
        player is None
        or player.deleted_at is not None
        or int(player.merchant_id) != merchant_id
        or not player.portal_token
    ):
        raise AuthError("查询链接已失效，请联系店员重新获取")

    if payload.get("pv") != password_fingerprint(player.portal_token):
        raise AuthError("查询码已重置，请联系店员获取新链接")

    merchant = session.get(Merchant, merchant_id)
    if merchant is None or merchant.status != "active":
        raise AuthError("门店暂不可用")
    if not options.player_portal_enabled(session, merchant_id):
        raise AuthError("门店暂未开放玩家端")

    return PlayerActor(
        id=int(player.id),
        game_id=player.game_id,
        merchant_id=merchant_id,
        merchant_name=merchant.name,
        is_blacklisted=bool(player.is_blacklisted),
    )


def require_admin(actor: Actor = Depends(get_current_user)) -> Actor:
    if not actor.is_admin:
        raise ForbiddenError("只有管理员可以操作")
    return actor


def require_salary_payer(actor: Actor = Depends(require_admin)) -> Actor:
    if not actor.can_pay_salary:
        raise ForbiddenError("当前账号没有发工资权限，请联系开发者开通")
    return actor


def require_superadmin(actor: Actor = Depends(get_current_user)) -> Actor:
    if not actor.is_superadmin:
        raise ForbiddenError("只有开发者账号可以操作")
    return actor

"""开发者（超管）控制台：跨商家管理商家与账号。

与门店接口的边界：
- 超管只做「商家 / 账号」运维，不进入任何门店的玩家、场次、流水。
- 门店管理员看不到、也改不了超管账号（列表过滤 + 取账号直接 404）。
"""

from __future__ import annotations

import json
import shutil
import sqlite3

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import db as dbmod
from app.deps import Actor
from app.errors import AppError, ForbiddenError, NotFoundError
from app.models import (
    Batch,
    CashHandover,
    ChannelFinanceConfig,
    ChannelFinanceEntry,
    ChannelFinanceVoucher,
    CheckinConfig,
    CheckinManualDay,
    CheckinReward,
    DividendSettlement,
    DividendSettlementBatch,
    DividendSettlementSession,
    GameSession,
    HonorReaction,
    LedgerEntry,
    LotteryConfig,
    LotteryDraw,
    LotteryGrant,
    LotteryPrize,
    Merchant,
    Player,
    PlayerComment,
    PlayerCommentLike,
    PlayerGroup,
    PlayerGroupMember,
    SalaryPayment,
    SessionPlayer,
    User,
    WorkbenchTable,
)
from app.security import hash_password, validate_password_strength
from app.services import options
from app.services.audit import write_audit
from app.services.users import (
    RESERVED_LOGIN_CODE,
    normalize_login_code,
    normalize_username,
    user_row,
)
from app.timeutil import now_cn, now_text

def _ensure_superadmin(actor: Actor) -> None:
    if not actor.is_superadmin:
        raise ForbiddenError("只有开发者账号可以操作")


def _merchant_or_404(session: Session, merchant_id: int) -> Merchant:
    merchant = session.get(Merchant, merchant_id)
    if merchant is None or merchant.is_system or merchant.deleted_at is not None:
        raise NotFoundError("找不到这个商家")
    return merchant


def merchant_row(session: Session, merchant: Merchant) -> dict:
    user_count = session.scalar(
        select(func.count())
        .select_from(User)
        .where(
            User.merchant_id == merchant.id,
            User.is_superadmin.is_(False),
            User.deleted_at.is_(None),
        )
    )
    player_count = session.scalar(
        select(func.count())
        .select_from(Player)
        .where(Player.merchant_id == merchant.id, Player.deleted_at.is_(None))
    )
    return {
        "id": merchant.id,
        "name": merchant.name,
        "login_code": merchant.login_code or "",
        "note": merchant.note,
        "status": merchant.status,
        "user_count": int(user_count or 0),
        "player_count": int(player_count or 0),
        "created_at": merchant.created_at,
        "updated_at": merchant.updated_at,
    }


def list_merchants(session: Session, actor: Actor) -> list[Merchant]:
    _ensure_superadmin(actor)
    return list(
        session.scalars(
            select(Merchant)
            .where(Merchant.is_system.is_(False), Merchant.deleted_at.is_(None))
            .order_by(Merchant.id)
        )
    )


def _clean_merchant_name(session: Session, raw: str, *, exclude_id: int | None = None) -> str:
    name = (raw or "").strip()
    if not name:
        raise AppError("商家名不能为空")
    if len(name) > 64:
        raise AppError("商家名不能超过 64 个字符")
    query = select(Merchant.id).where(Merchant.name == name, Merchant.deleted_at.is_(None))
    if exclude_id is not None:
        query = query.where(Merchant.id != exclude_id)
    if session.scalar(query) is not None:
        raise AppError("商家名已被占用")
    return name


def _clean_login_code(
    session: Session, raw: str, *, exclude_id: int | None = None
) -> str:
    code = normalize_login_code(raw)
    if code == RESERVED_LOGIN_CODE:
        raise AppError(f"{RESERVED_LOGIN_CODE} 为系统保留编码，请换一个")
    query = select(Merchant.id).where(Merchant.login_code == code, Merchant.deleted_at.is_(None))
    if exclude_id is not None:
        query = query.where(Merchant.id != exclude_id)
    if session.scalar(query) is not None:
        raise AppError("门店编码已被占用，请换一个")
    return code


def _generate_default_login_code(session: Session, merchant_id: int) -> str:
    candidate = f"m{merchant_id}"
    suffix = 2
    while (
        candidate == RESERVED_LOGIN_CODE
        or session.scalar(
            select(Merchant.id).where(
                Merchant.login_code == candidate,
                Merchant.deleted_at.is_(None),
            )
        )
        is not None
    ):
        candidate = f"m{merchant_id}-{suffix}"
        suffix += 1
    return candidate


def _create_merchant_admin(
    session: Session,
    actor: Actor,
    merchant: Merchant,
    *,
    username: str,
    password: str,
    display_name: str,
    ip: str,
) -> User:
    if not password:
        raise AppError("请填写管理员的初始密码")
    name = normalize_username(username)
    validate_password_strength(password, name)
    if (
        session.scalar(
            select(User.id).where(
                User.merchant_id == merchant.id,
                User.username == name,
                User.deleted_at.is_(None),
            )
        )
        is not None
    ):
        raise AppError(f"该商家下用户名 {name} 已存在")
    stamp = now_text()
    user = User(
        merchant_id=merchant.id,
        username=name,
        password_hash=hash_password(password),
        display_name=(display_name or "").strip()[:64],
        role="admin",
        is_active=True,
        is_superadmin=False,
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
        detail=f"开发者新建管理员 {name}",
        ip=ip,
    )
    return user


def create_merchant(
    session: Session,
    actor: Actor,
    *,
    name: str,
    note: str = "",
    login_code: str | None = None,
    admin_username: str | None = None,
    admin_password: str | None = None,
    admin_display_name: str = "",
    ip: str = "",
) -> tuple[Merchant, User | None]:
    _ensure_superadmin(actor)
    clean = _clean_merchant_name(session, name)
    clean_code = (
        _clean_login_code(session, login_code)
        if login_code is not None and login_code.strip()
        else None
    )
    if admin_username and not admin_password:
        raise AppError("填写了管理员用户名，就要同时填写初始密码")
    if admin_password and not admin_username:
        raise AppError("填写了初始密码，就要同时填写管理员用户名")

    stamp = now_text()
    merchant = Merchant(
        name=clean,
        note=(note or "").strip()[:200],
        login_code=clean_code,
        status="active",
        is_system=False,
        created_at=stamp,
        updated_at=stamp,
    )
    session.add(merchant)
    session.flush()
    if not merchant.login_code:
        merchant.login_code = _generate_default_login_code(session, merchant.id)
        session.flush()
    options.seed_defaults(session, merchant.id, actor.id)

    admin = None
    if admin_username:
        admin = _create_merchant_admin(
            session,
            actor,
            merchant,
            username=admin_username,
            password=admin_password or "",
            display_name=admin_display_name,
            ip=ip,
        )

    write_audit(
        session,
        merchant_id=merchant.id,
        user_id=actor.id,
        action="create_merchant",
        target_type="merchant",
        target_id=merchant.id,
        detail=f"开发者开通商家 {merchant.name}",
        ip=ip,
    )
    return merchant, admin


def update_merchant(
    session: Session,
    actor: Actor,
    merchant_id: int,
    *,
    name: str | None = None,
    note: str | None = None,
    login_code: str | None = None,
    status: str | None = None,
    ip: str = "",
) -> Merchant:
    _ensure_superadmin(actor)
    merchant = _merchant_or_404(session, merchant_id)
    changes: list[str] = []

    if name is not None:
        clean = _clean_merchant_name(session, name, exclude_id=merchant.id)
        if clean != merchant.name:
            merchant.name = clean
            changes.append("商家名")
    if login_code is not None:
        clean_code = _clean_login_code(session, login_code, exclude_id=merchant.id)
        if clean_code != (merchant.login_code or ""):
            merchant.login_code = clean_code
            changes.append("门店编码")
    if note is not None:
        merchant.note = note.strip()[:200]
        changes.append("备注")
    if status is not None:
        if status not in ("active", "disabled"):
            raise AppError("商家状态只能是 active 或 disabled")
        if status != merchant.status:
            merchant.status = status
            changes.append("停用" if status == "disabled" else "启用")
    if not changes:
        return merchant

    merchant.updated_at = now_text()
    write_audit(
        session,
        merchant_id=merchant.id,
        user_id=actor.id,
        action="update_merchant",
        target_type="merchant",
        target_id=merchant.id,
        detail="开发者修改商家：" + "、".join(changes),
        ip=ip,
    )
    return merchant


def list_users(session: Session, actor: Actor, merchant_id: int) -> list[User]:
    _ensure_superadmin(actor)
    _merchant_or_404(session, merchant_id)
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
    merchant_id: int,
    *,
    username: str,
    password: str,
    display_name: str = "",
    role: str = "staff",
    ip: str = "",
) -> User:
    _ensure_superadmin(actor)
    merchant = _merchant_or_404(session, merchant_id)
    if merchant.status != "active":
        raise AppError("商家已停用，先启用再开账号")
    name = normalize_username(username)
    validate_password_strength(password, name)
    if role not in ("admin", "staff"):
        raise AppError("角色不正确")
    if (
        session.scalar(
            select(User.id).where(
                User.merchant_id == merchant.id,
                User.username == name,
                User.deleted_at.is_(None),
            )
        )
        is not None
    ):
        raise AppError("该商家下已存在该用户名")

    stamp = now_text()
    user = User(
        merchant_id=merchant.id,
        username=name,
        password_hash=hash_password(password),
        display_name=(display_name or "").strip()[:64],
        role=role,
        is_active=True,
        is_superadmin=False,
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
        detail=f"开发者新建 {role} 账号 {name}",
        ip=ip,
    )
    return user


def _user_or_404(session: Session, user_id: int) -> User:
    user = session.get(User, user_id)
    if user is None or user.is_superadmin or user.deleted_at is not None:
        raise NotFoundError("找不到这个账号")
    merchant = session.get(Merchant, user.merchant_id)
    if merchant is None or merchant.deleted_at is not None:
        raise NotFoundError("找不到这个账号")
    return user


def update_user(
    session: Session,
    actor: Actor,
    user_id: int,
    *,
    display_name: str | None = None,
    role: str | None = None,
    is_active: bool | None = None,
    can_edit_ledger_operator: bool | None = None,
    can_pay_salary: bool | None = None,
    hide_in_dashboard: bool | None = None,
    ip: str = "",
) -> User:
    _ensure_superadmin(actor)
    user = _user_or_404(session, user_id)
    if role is not None and role not in ("admin", "staff"):
        raise AppError("角色不正确")

    losing_admin = user.role == "admin" and user.is_active and (
        role == "staff" or is_active is False
    )
    if losing_admin:
        others = session.scalar(
            select(func.count())
            .select_from(User)
            .where(
                User.merchant_id == user.merchant_id,
                User.is_superadmin.is_(False),
                User.role == "admin",
                User.is_active.is_(True),
                User.deleted_at.is_(None),
                User.id != user.id,
            )
        )
        if int(others or 0) <= 0:
            raise AppError("这是该商家最后一个启用的管理员，请先加一个管理员")

    effective_role = role if role is not None else user.role
    if can_pay_salary is True and effective_role != "admin":
        raise AppError("只有管理员账号可以开启发工资权限")

    if display_name is not None:
        user.display_name = display_name.strip()[:64]
    if role is not None:
        user.role = role
        if role == "staff":
            user.can_pay_salary = False
    if is_active is not None:
        user.is_active = is_active
    if can_edit_ledger_operator is not None:
        user.can_edit_ledger_operator = bool(can_edit_ledger_operator)
    if can_pay_salary is not None and effective_role == "admin":
        user.can_pay_salary = bool(can_pay_salary)
    if hide_in_dashboard is not None:
        user.hide_in_dashboard = bool(hide_in_dashboard)
    user.updated_at = now_text()
    write_audit(
        session,
        merchant_id=user.merchant_id,
        user_id=actor.id,
        action="update_user",
        target_type="user",
        target_id=user.id,
        detail=f"开发者修改账号 {user.username}",
        ip=ip,
    )
    return user


def reset_password(
    session: Session,
    actor: Actor,
    user_id: int,
    new_password: str,
    ip: str = "",
) -> None:
    _ensure_superadmin(actor)
    user = _user_or_404(session, user_id)
    validate_password_strength(new_password, user.username)
    stamp = now_text()
    user.password_hash = hash_password(new_password)
    user.password_changed_at = stamp
    user.updated_at = stamp
    write_audit(
        session,
        merchant_id=user.merchant_id,
        user_id=actor.id,
        action="reset_password",
        target_type="user",
        target_id=user.id,
        detail=f"开发者重置 {user.username} 的密码",
        ip=ip,
    )


# ---------------------------------------------------------------- 清空商家经营数据
# 只删「玩家 / 场次 / 班次 / 流水 / 交接 / 分红结算」，
# 保留商家、账号、店铺设置与审计日志（清空动作本身也写一条审计）。


def _purge_counts(session: Session, merchant_id: int) -> dict:
    session_ids = select(GameSession.id).where(GameSession.merchant_id == merchant_id)

    def count(stmt) -> int:
        return int(session.scalar(stmt) or 0)

    return {
        "players": count(
            select(func.count()).select_from(Player).where(Player.merchant_id == merchant_id)
        ),
        "players_alive": count(
            select(func.count())
            .select_from(Player)
            .where(Player.merchant_id == merchant_id, Player.deleted_at.is_(None))
        ),
        "batches": count(
            select(func.count()).select_from(Batch).where(Batch.merchant_id == merchant_id)
        ),
        "batches_open": count(
            select(func.count())
            .select_from(Batch)
            .where(Batch.merchant_id == merchant_id, Batch.status == "open")
        ),
        "sessions": count(
            select(func.count())
            .select_from(GameSession)
            .where(GameSession.merchant_id == merchant_id)
        ),
        "session_players": count(
            select(func.count())
            .select_from(SessionPlayer)
            .where(SessionPlayer.session_id.in_(session_ids))
        ),
        "ledger": count(
            select(func.count())
            .select_from(LedgerEntry)
            .where(LedgerEntry.merchant_id == merchant_id)
        ),
        "handovers": count(
            select(func.count())
            .select_from(CashHandover)
            .where(CashHandover.merchant_id == merchant_id)
        ),
        "settlements": count(
            select(func.count())
            .select_from(DividendSettlement)
            .where(DividendSettlement.merchant_id == merchant_id)
        ),
        "settlement_claims": count(
            select(func.count())
            .select_from(DividendSettlementSession)
            .where(DividendSettlementSession.merchant_id == merchant_id)
        ),
    }


def purge_preview(session: Session, actor: Actor, merchant_id: int) -> dict:
    """清空前预览：删多少、留什么、当前在库多少。只读。"""
    _ensure_superadmin(actor)
    merchant = _merchant_or_404(session, merchant_id)
    counts = _purge_counts(session, merchant_id)
    open_batch = session.scalar(
        select(Batch)
        .where(Batch.merchant_id == merchant_id, Batch.status == "open")
        .order_by(Batch.id.desc())
    )
    warnings: list[str] = []
    if counts["batches_open"]:
        warnings.append("有进行中的班次，会连同在库现金记录一起删除")
    if counts["players_alive"]:
        warnings.append("玩家押金余额会一并清空，清空后无法对账历史")
    if counts["settlements"]:
        warnings.append("已结算的分红记录会被删除，历史工资凭证需自行留存")
    return {
        "merchant": {
            "id": merchant.id,
            "name": merchant.name,
            "status": merchant.status,
        },
        "counts": counts,
        "deposit_total_cents": int(
            session.scalar(
                select(func.coalesce(func.sum(Player.deposit_cents), 0)).where(
                    Player.merchant_id == merchant_id,
                    Player.deleted_at.is_(None),
                )
            )
            or 0
        ),
        "open_batch": (
            {"id": open_batch.id, "opened_at": open_batch.opened_at} if open_batch else None
        ),
        "keep": {"accounts": True, "settings": True, "merchant": True},
        "warnings": warnings,
    }


def delete_merchant(
    session: Session,
    actor: Actor,
    merchant_id: int,
    *,
    confirm_name: str,
    ip: str = "",
) -> dict:
    """归档删除已停用商家：隐藏并释放名称与门店编码，同步归档其账号，保留审计日志。"""
    _ensure_superadmin(actor)
    merchant = _merchant_or_404(session, merchant_id)
    if merchant.id == actor.merchant_id:
        raise AppError("不能删除自己所在的商家")
    if merchant.status != "disabled":
        raise AppError("请先停用该商家后再删除")
    if (confirm_name or "").strip() != merchant.name:
        raise AppError("商家名不一致，未执行删除")

    stamp = now_text()
    mid = int(merchant.id)
    mname = merchant.name
    mcode = merchant.login_code or ""

    merchant.status = "disabled"
    merchant.deleted_at = stamp
    merchant.updated_at = stamp
    session.execute(
        update(User)
        .where(User.merchant_id == mid, User.deleted_at.is_(None))
        .values(
            is_active=False,
            deleted_at=stamp,
            salary_quick_token=None,
            updated_at=stamp,
        )
    )
    session.flush()
    write_audit(
        session,
        merchant_id=mid,
        user_id=actor.id,
        action="delete_merchant",
        target_type="merchant",
        target_id=mid,
        detail=f"开发者归档删除商家 {mname}（释放名称与编码 {mcode or '-'}，保留历史审计记录）",
        ip=ip,
    )
    return {"id": mid, "name": mname, "login_code": mcode}


def _backup_before_purge(merchant_id: int) -> str:
    """整库备份到 backups/pre-purge-<商家>-<时间>.db，返回文件名。失败即中止清空。"""
    source = dbmod.current_path().resolve()
    folder = source.parent / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = now_cn().strftime("%Y%m%d-%H%M%S")
    target = folder / f"pre-purge-{merchant_id}-{stamp}.db"

    src = sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True)
    try:
        dst = sqlite3.connect(str(target))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    return target.name


def purge_merchant_data(
    session: Session,
    actor: Actor,
    merchant_id: int,
    *,
    confirm_name: str,
    note: str = "",
    ip: str = "",
) -> dict:
    """清空指定商家的经营数据。不可恢复，删除前整库备份。"""
    _ensure_superadmin(actor)
    merchant = _merchant_or_404(session, merchant_id)
    if merchant.id == actor.merchant_id:
        raise AppError("不能清空自己所在的商家")
    if (confirm_name or "").strip() != merchant.name:
        raise AppError("商家名不一致，未执行清空")

    counts = _purge_counts(session, merchant_id)
    backup = _backup_before_purge(merchant_id)

    session_ids = select(GameSession.id).where(GameSession.merchant_id == merchant_id)
    group_ids = select(PlayerGroup.id).where(PlayerGroup.merchant_id == merchant_id)
    # 严格按子表 → 父表顺序清理，避免 PRAGMA foreign_keys=ON 下外键约束报错
    session.execute(
        delete(LotteryDraw).where(LotteryDraw.merchant_id == merchant_id)
    )
    session.execute(
        delete(LotteryGrant).where(LotteryGrant.merchant_id == merchant_id)
    )
    session.execute(
        delete(LotteryPrize).where(LotteryPrize.merchant_id == merchant_id)
    )
    session.execute(
        delete(LotteryConfig).where(LotteryConfig.merchant_id == merchant_id)
    )
    session.execute(
        delete(CheckinReward).where(CheckinReward.merchant_id == merchant_id)
    )
    session.execute(
        delete(CheckinManualDay).where(CheckinManualDay.merchant_id == merchant_id)
    )
    session.execute(
        delete(CheckinConfig).where(CheckinConfig.merchant_id == merchant_id)
    )
    session.execute(
        delete(SalaryPayment).where(SalaryPayment.merchant_id == merchant_id)
    )
    session.execute(
        delete(DividendSettlementSession).where(
            DividendSettlementSession.merchant_id == merchant_id
        )
    )
    session.execute(
        delete(DividendSettlementBatch).where(
            DividendSettlementBatch.merchant_id == merchant_id
        )
    )
    session.execute(
        delete(DividendSettlement).where(DividendSettlement.merchant_id == merchant_id)
    )
    session.execute(delete(CashHandover).where(CashHandover.merchant_id == merchant_id))
    session.execute(delete(SessionPlayer).where(SessionPlayer.session_id.in_(session_ids)))
    session.execute(
        update(LedgerEntry)
        .where(LedgerEntry.merchant_id == merchant_id)
        .values(reverses_ledger_id=None)
    )
    session.execute(delete(LedgerEntry).where(LedgerEntry.merchant_id == merchant_id))
    session.execute(delete(GameSession).where(GameSession.merchant_id == merchant_id))
    session.execute(delete(Batch).where(Batch.merchant_id == merchant_id))
    session.execute(
        delete(ChannelFinanceVoucher).where(
            ChannelFinanceVoucher.merchant_id == merchant_id
        )
    )
    session.execute(
        delete(ChannelFinanceEntry).where(
            ChannelFinanceEntry.merchant_id == merchant_id
        )
    )
    session.execute(
        delete(ChannelFinanceConfig).where(
            ChannelFinanceConfig.merchant_id == merchant_id
        )
    )
    session.execute(
        delete(HonorReaction).where(HonorReaction.merchant_id == merchant_id)
    )
    session.execute(
        delete(PlayerCommentLike).where(
            PlayerCommentLike.merchant_id == merchant_id
        )
    )
    session.execute(
        update(PlayerComment)
        .where(PlayerComment.merchant_id == merchant_id)
        .values(parent_id=None)
    )
    session.execute(
        delete(PlayerComment).where(PlayerComment.merchant_id == merchant_id)
    )
    session.execute(
        delete(PlayerGroupMember).where(PlayerGroupMember.group_id.in_(group_ids))
    )
    session.execute(
        delete(PlayerGroup).where(PlayerGroup.merchant_id == merchant_id)
    )
    session.execute(
        delete(WorkbenchTable).where(WorkbenchTable.merchant_id == merchant_id)
    )
    session.execute(
        update(User)
        .where(User.merchant_id == merchant_id, User.salary_player_id.is_not(None))
        .values(salary_player_id=None)
    )
    session.execute(delete(Player).where(Player.merchant_id == merchant_id))

    voucher_dir = dbmod.current_path().resolve().parent / "channel_vouchers" / str(merchant_id)
    if voucher_dir.exists():
        shutil.rmtree(voucher_dir, ignore_errors=True)
    session_img_dir = dbmod.current_path().resolve().parent / "session_images" / f"m{merchant_id}"
    if session_img_dir.exists():
        shutil.rmtree(session_img_dir, ignore_errors=True)

    write_audit(
        session,
        merchant_id=merchant_id,
        user_id=actor.id,
        action="purge_merchant_data",
        target_type="merchant",
        target_id=merchant_id,
        detail=(
            f"清空「{merchant.name}」经营数据："
            f"玩家 {counts['players']}、班次 {counts['batches']}、局 {counts['sessions']}、"
            f"流水 {counts['ledger']}、分红结算 {counts['settlements']}；"
            f"备份 {backup}；备注 {note or '无'}"
        ),
        ip=ip,
    )
    return {"merchant_id": merchant_id, "merchant_name": merchant.name, "counts": counts, "backup": backup}

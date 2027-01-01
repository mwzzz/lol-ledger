"""SQLAlchemy 模型。表结构以 migrations.TABLE_STATEMENTS 为准。"""

from __future__ import annotations

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Merchant(Base):
    __tablename__ = "merchants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    note: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(16), default="active")
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)
    login_code: Mapped[str | None] = mapped_column(String(24), nullable=True)
    custodian_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    deleted_at: Mapped[str | None] = mapped_column(String(40), nullable=True)

    @property
    def is_active(self) -> bool:
        return self.status == "active"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    username: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(128))
    display_name: Mapped[str] = mapped_column(String(64), default="")
    role: Mapped[str] = mapped_column(String(16))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_superadmin: Mapped[bool] = mapped_column(Boolean, default=False)
    can_edit_ledger_operator: Mapped[bool] = mapped_column(Boolean, default=False)
    can_pay_salary: Mapped[bool] = mapped_column(Boolean, default=False)
    hide_in_dashboard: Mapped[bool] = mapped_column(Boolean, default=False)
    salary_player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id"), nullable=True
    )
    salary_pay_method: Mapped[str] = mapped_column(String(16), default="deposit")
    salary_quick_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dividend_rate_percent: Mapped[int | None] = mapped_column(Integer, nullable=True)
    password_changed_at: Mapped[str] = mapped_column(String(40))
    last_login_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    deleted_at: Mapped[str | None] = mapped_column(String(40), nullable=True)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


class Player(Base):
    __tablename__ = "players"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    game_id: Mapped[str] = mapped_column(String(64))
    nickname: Mapped[str] = mapped_column(String(64), default="")
    account: Mapped[str] = mapped_column(String(64), default="")
    remark: Mapped[str] = mapped_column(String(200), default="")
    is_blacklisted: Mapped[bool] = mapped_column(Boolean, default=False)
    deposit_cents: Mapped[int] = mapped_column(Integer, default=0)
    bonus_cents: Mapped[int] = mapped_column(Integer, default=0)
    custom_tea_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    portal_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    portal_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    honor_motto: Mapped[str] = mapped_column(String(40), default="")
    honor_motto_updated_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    checkin_enrolled: Mapped[bool] = mapped_column(Boolean, default=False)
    checkin_enrolled_on: Mapped[str | None] = mapped_column(String(16), nullable=True)
    games_played: Mapped[int] = mapped_column(Integer, default=0)
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    account_updated_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    account_updated_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    deleted_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    purged_at: Mapped[str | None] = mapped_column(String(40), nullable=True)

    creator: Mapped[User | None] = relationship(User, foreign_keys=[creator_id], lazy="joined")


class Batch(Base):
    __tablename__ = "batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    label: Mapped[str] = mapped_column(String(64), default="")
    note: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(16))
    opened_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    opened_at: Mapped[str] = mapped_column(String(40))
    closed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    closed_at: Mapped[str | None] = mapped_column(String(40), nullable=True)

    session_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    player_times: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tea_total_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    add_total_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    refund_total_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deduct_total_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    transfer_out_total_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    transfer_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    net_change_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deposit_total_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dividend_rate_percent: Mapped[int | None] = mapped_column(Integer, default=50)
    # 交班时固化：percent=按茶水比例，fixed=每局固定金额
    dividend_mode: Mapped[str] = mapped_column(String(16), default="percent")
    dividend_fixed_cents: Mapped[int] = mapped_column(Integer, default=0)


class GameSession(Base):
    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    name: Mapped[str] = mapped_column(String(64), default="")
    played_at: Mapped[str] = mapped_column(String(40))
    tea_fee_cents: Mapped[int] = mapped_column(Integer, default=0)
    mode: Mapped[str] = mapped_column(String(16), default="normal")
    settle_stake_cents: Mapped[int] = mapped_column(Integer, default=0)
    skip_tea: Mapped[bool] = mapped_column(Boolean, default=False)
    match_image_path: Mapped[str | None] = mapped_column(String(200), nullable=True)
    match_image_mime: Mapped[str | None] = mapped_column(String(64), nullable=True)
    external_game_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    operator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    player_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String(40))
    voided_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    voided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    void_note: Mapped[str] = mapped_column(String(200), default="")

    operator: Mapped[User | None] = relationship(
        User, foreign_keys=[operator_id], lazy="joined"
    )
    voider: Mapped[User | None] = relationship(
        User, foreign_keys=[voided_by], lazy="joined"
    )


class SessionPlayer(Base):
    __tablename__ = "session_players"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"))
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    tea_fee_cents: Mapped[int] = mapped_column(Integer, default=0)
    balance_before_cents: Mapped[int] = mapped_column(Integer, default=0)
    balance_after_cents: Mapped[int] = mapped_column(Integer, default=0)
    ledger_id: Mapped[int | None] = mapped_column(ForeignKey("ledger.id"), nullable=True)
    side: Mapped[str] = mapped_column(String(8), default="")
    settle_cents: Mapped[int] = mapped_column(Integer, default=0)
    settle_ledger_id: Mapped[int | None] = mapped_column(
        ForeignKey("ledger.id"), nullable=True
    )

    player: Mapped[Player | None] = relationship(Player, lazy="joined")


class LedgerEntry(Base):
    __tablename__ = "ledger"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    batch_id: Mapped[int | None] = mapped_column(ForeignKey("batches.id"), nullable=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("sessions.id"), nullable=True)
    reason: Mapped[str] = mapped_column(String(24))
    amount_cents: Mapped[int] = mapped_column(Integer)
    balance_before_cents: Mapped[int] = mapped_column(Integer)
    balance_after_cents: Mapped[int] = mapped_column(Integer)
    bonus_amount_cents: Mapped[int] = mapped_column(Integer, default=0)
    deposit_after_cents: Mapped[int] = mapped_column(Integer, default=0)
    bonus_after_cents: Mapped[int] = mapped_column(Integer, default=0)
    reverses_ledger_id: Mapped[int | None] = mapped_column(
        ForeignKey("ledger.id"), nullable=True
    )
    counterparty_player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id"), nullable=True
    )
    transfer_group_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    operator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    summary_operator_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[str] = mapped_column(String(40))


class SalaryPayment(Base):
    """发工资记录：把某位店员某「工资日」的分红加押金到其绑定账户。

    每人每工资日只留一条未冲销记录（DB 级防重复发）；撤销写反向退押金并置 voided_at。
    """

    __tablename__ = "salary_payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id"), nullable=True
    )
    pay_method: Mapped[str] = mapped_column(String(16), default="deposit")
    amount_cents: Mapped[int] = mapped_column(Integer)
    wage_date: Mapped[str] = mapped_column(String(10))
    period_start: Mapped[str] = mapped_column(String(40), default="")
    period_end: Mapped[str] = mapped_column(String(40), default="")
    batch_id: Mapped[str] = mapped_column(String(32), default="")
    ledger_entry_id: Mapped[int | None] = mapped_column(
        ForeignKey("ledger.id"), nullable=True
    )
    paid_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    voided_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    voided_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[str] = mapped_column(String(40))


class CashHandover(Base):
    """交班时的现金拆分：茶水营业款上缴管理员，押金余额交给下一保管人。"""

    __tablename__ = "cash_handovers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"))
    from_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    deposit_to_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    tea_to_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    deposit_cents: Mapped[int] = mapped_column(Integer, default=0)
    tea_cents: Mapped[int] = mapped_column(Integer, default=0)
    deposit_method: Mapped[str] = mapped_column(String(16), default="wechat")
    tea_method: Mapped[str] = mapped_column(String(16), default="wechat")
    note: Mapped[str] = mapped_column(String(200), default="")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[str] = mapped_column(String(40))


class MerchantSetting(Base):
    __tablename__ = "merchant_settings"

    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), primary_key=True)
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[str] = mapped_column(String(40))
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)


class RechargeCampaign(Base):
    """充值活动档位：满 threshold_cents 送 bonus_cents，每笔取最高档一次。"""

    __tablename__ = "recharge_campaigns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    threshold_cents: Mapped[int] = mapped_column(Integer)
    bonus_cents: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int | None] = mapped_column(
        ForeignKey("merchants.id"), nullable=True
    )
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(32))
    target_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[str] = mapped_column(Text, default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[str] = mapped_column(String(40))


class DividendSettlement(Base):
    """一次分红结算：某个操作人在一个日期区间内已关班批次的汇总。"""

    __tablename__ = "dividend_settlements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    username_snapshot: Mapped[str] = mapped_column(String(64))
    display_name_snapshot: Mapped[str] = mapped_column(String(64), default="")
    period_start: Mapped[str] = mapped_column(String(40))
    period_end: Mapped[str] = mapped_column(String(40))
    session_count: Mapped[int] = mapped_column(Integer, default=0)
    player_times: Mapped[int] = mapped_column(Integer, default=0)
    tea_cents: Mapped[int] = mapped_column(Integer, default=0)
    dividend_cents: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str] = mapped_column(String(200), default="")
    settled_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[str] = mapped_column(String(40))
    voided_at: Mapped[str | None] = mapped_column(String(40), default=None)
    voided_by: Mapped[int | None] = mapped_column(Integer, default=None)
    void_note: Mapped[str] = mapped_column(String(200), default="")


class DividendSettlementSession(Base):
    """结算认领的每一局。session_id 在未冲销的行里唯一，一局不可能被付两次。"""

    __tablename__ = "dividend_settlement_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    settlement_id: Mapped[int] = mapped_column(ForeignKey("dividend_settlements.id"))
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    tea_cents: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String(40))
    voided_at: Mapped[str | None] = mapped_column(String(40), default=None)


class DividendSettlementBatch(Base):
    """结算覆盖的班次。batch_id 唯一，保证一个班次不会被重复结算。"""

    __tablename__ = "dividend_settlement_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    settlement_id: Mapped[int] = mapped_column(ForeignKey("dividend_settlements.id"))
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    session_count: Mapped[int] = mapped_column(Integer, default=0)
    player_times: Mapped[int] = mapped_column(Integer, default=0)
    tea_cents: Mapped[int] = mapped_column(Integer, default=0)
    dividend_cents: Mapped[int] = mapped_column(Integer, default=0)


class ToolList(Base):
    """常用名单的分类，例如「打手」「免押金」。"""

    __tablename__ = "tool_lists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    name: Mapped[str] = mapped_column(String(32))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))

    items: Mapped[list[ToolItem]] = relationship(
        "ToolItem",
        back_populates="parent",
        cascade="all, delete-orphan",
        order_by="ToolItem.sort_order",
        lazy="selectin",
    )


class ToolItem(Base):
    """名单里的一条记录，content 是名字，note 是可选备注。"""

    __tablename__ = "tool_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("tool_lists.id"))
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    content: Mapped[str] = mapped_column(String(64))
    note: Mapped[str] = mapped_column(String(100), default="")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String(40))

    parent: Mapped[ToolList] = relationship("ToolList", back_populates="items")


class QueueEntry(Base):
    """排队登记（小工具）。按自然日展示，跨天不影响历史记录。"""

    __tablename__ = "queue_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    game_id: Mapped[str] = mapped_column(String(64))
    note: Mapped[str] = mapped_column(String(100), default="")
    status: Mapped[str] = mapped_column(String(16), default="waiting")
    operator_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40))
    called_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    finished_at: Mapped[str | None] = mapped_column(String(40), nullable=True)

    operator: Mapped[User | None] = relationship(User, lazy="joined")


class RosterConfig(Base):
    """小工具「报名名单」每商家配置：页内标题与自定义列定义。"""

    __tablename__ = "roster_configs"

    merchant_id: Mapped[int] = mapped_column(
        ForeignKey("merchants.id"), primary_key=True
    )
    title: Mapped[str] = mapped_column(String(64), default="报名名单")
    extra_columns: Mapped[str] = mapped_column(Text, default="[]")
    updated_at: Mapped[str] = mapped_column(String(40))


class RosterEntry(Base):
    """小工具「报名名单」单条报名记录：固定三列 + 自定义列 JSON。"""

    __tablename__ = "roster_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    game_id: Mapped[str] = mapped_column(String(80), default="")
    rank_text: Mapped[str] = mapped_column(String(40), default="")
    role_text: Mapped[str] = mapped_column(String(80), default="")
    extra_values: Mapped[str] = mapped_column(Text, default="{}")
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    updated_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))


class ChannelFinanceConfig(Base):
    """频道收支期初结余与支出预设配置（按商家一行为止）。"""

    __tablename__ = "channel_finance_configs"

    merchant_id: Mapped[int] = mapped_column(
        ForeignKey("merchants.id"), primary_key=True
    )
    opening_balance_cents: Mapped[int] = mapped_column(Integer, default=0)
    opening_note: Mapped[str] = mapped_column(String(200), default="")
    expense_presets: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_at: Mapped[str] = mapped_column(String(40))


class ChannelFinanceEntry(Base):
    """频道收支明细：发工资自动入账（按工资日去重）与管理员手动支出/其他收入。"""

    __tablename__ = "channel_finance_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    kind: Mapped[str] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(16))
    amount_cents: Mapped[int] = mapped_column(Integer)
    occurred_on: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(300), default="")
    handler_name: Mapped[str] = mapped_column(String(64), default="")
    recorder_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    salary_wage_date: Mapped[str | None] = mapped_column(String(16), nullable=True)
    salary_period_start: Mapped[str] = mapped_column(String(40), default="")
    salary_period_end: Mapped[str] = mapped_column(String(40), default="")
    salary_tea_cents: Mapped[int] = mapped_column(Integer, default=0)
    salary_dividend_cents: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    voided_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    voided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    void_note: Mapped[str] = mapped_column(String(200), default="")


class ChannelFinanceVoucher(Base):
    """频道收支凭证图片元数据（文件保存在 data/channel_vouchers）。"""

    __tablename__ = "channel_finance_vouchers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("channel_finance_entries.id"))
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    file_name: Mapped[str] = mapped_column(String(200))
    stored_path: Mapped[str] = mapped_column(String(300))
    mime_type: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[str] = mapped_column(String(40))


class PlayerComment(Base):
    """玩家墙评论（parent_id 为空是主评论，非空是楼中楼回复；软删除留痕）。"""

    __tablename__ = "player_comments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    target_player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    author_player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("player_comments.id"), nullable=True
    )
    reply_to_player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id"), nullable=True
    )
    content: Mapped[str] = mapped_column(String(200))
    is_anonymous: Mapped[bool] = mapped_column(Boolean, default=False)
    like_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String(40))
    deleted_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    deleted_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    deleted_by_player_id: Mapped[int | None] = mapped_column(
        ForeignKey("players.id"), nullable=True
    )


class PlayerCommentLike(Base):
    """玩家评论点赞记录（一人一条幂等）。"""

    __tablename__ = "player_comment_likes"

    comment_id: Mapped[int] = mapped_column(
        ForeignKey("player_comments.id"), primary_key=True
    )
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"), primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    created_at: Mapped[str] = mapped_column(String(40))


class CheckinConfig(Base):
    """频道签到活动配置（每商家一行）。"""

    __tablename__ = "checkin_configs"

    merchant_id: Mapped[int] = mapped_column(
        ForeignKey("merchants.id"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    start_date: Mapped[str] = mapped_column(String(16), default="")
    reward_operator_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    milestones: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    updated_at: Mapped[str] = mapped_column(String(40))


class CheckinReward(Base):
    """频道签到自动发奖记录（同一轮同一档位唯一，防重发）。"""

    __tablename__ = "checkin_rewards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    cycle_start_date: Mapped[str] = mapped_column(String(16))
    milestone_days: Mapped[int] = mapped_column(Integer)
    reward_cents: Mapped[int] = mapped_column(Integer)
    achieved_on: Mapped[str] = mapped_column(String(16))
    trigger_session_id: Mapped[int | None] = mapped_column(
        ForeignKey("sessions.id"), nullable=True
    )
    ledger_entry_id: Mapped[int | None] = mapped_column(
        ForeignKey("ledger.id"), nullable=True
    )
    channel_entry_id: Mapped[int | None] = mapped_column(
        ForeignKey("channel_finance_entries.id"), nullable=True
    )
    operator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[str] = mapped_column(String(40))


class WorkbenchTable(Base):
    """记账清包工作台桌卡（每桌最多 10 人，全店实时共享）。"""

    __tablename__ = "workbench_tables"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    name: Mapped[str] = mapped_column(String(40))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    player_ids: Mapped[str] = mapped_column(Text, default="[]")
    updated_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))


class PlayerGroup(Base):
    """按账号独立的玩家自定义快捷筛选分组。"""

    __tablename__ = "player_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(32))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))


class PlayerGroupMember(Base):
    """玩家自定义分组成员关系。"""

    __tablename__ = "player_group_members"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int] = mapped_column(
        ForeignKey("player_groups.id", ondelete="CASCADE")
    )
    player_id: Mapped[int] = mapped_column(
        ForeignKey("players.id", ondelete="CASCADE")
    )
    created_at: Mapped[str] = mapped_column(String(40))


class HonorConfig(Base):
    """荣誉榜配置（每商家一行，胜负与积分由有效清包局动态计算）。"""

    __tablename__ = "honor_configs"

    merchant_id: Mapped[int] = mapped_column(
        ForeignKey("merchants.id"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    public_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    score_name: Mapped[str] = mapped_column(String(32), default="")
    base_score: Mapped[int] = mapped_column(Integer, default=1000)
    win_delta: Mapped[int] = mapped_column(Integer, default=25)
    loss_delta: Mapped[int] = mapped_column(Integer, default=20)
    floor_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    min_score: Mapped[int] = mapped_column(Integer, default=0)
    min_games: Mapped[int] = mapped_column(Integer, default=5)
    unicorn_min: Mapped[int] = mapped_column(Integer, default=1250)
    top_min: Mapped[int] = mapped_column(Integer, default=1100)
    middle_min: Mapped[int] = mapped_column(Integer, default=950)
    low_min: Mapped[int] = mapped_column(Integer, default=850)
    season_start_date: Mapped[str] = mapped_column(String(16), default="")
    updated_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    updated_at: Mapped[str] = mapped_column(String(40), default="")


class HonorReaction(Base):
    __tablename__ = "honor_reactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    target_player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    actor_player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    reaction_type: Mapped[str] = mapped_column(String(16))
    reacted_on: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[str] = mapped_column(String(40))


class CheckinManualDay(Base):
    __tablename__ = "checkin_manual_days"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    checked_on: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(String(200), default="")
    operator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[str] = mapped_column(String(40))


class LotteryConfig(Base):
    """玩家端幸运抽奖配置（每商家一行）。"""

    __tablename__ = "lottery_configs"

    merchant_id: Mapped[int] = mapped_column(
        ForeignKey("merchants.id"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    min_games: Mapped[int] = mapped_column(Integer, default=7)
    max_draws_per_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reset_hour: Mapped[int] = mapped_column(Integer, default=0)
    reward_operator_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    show_probability: Mapped[bool] = mapped_column(Boolean, default=True)
    show_winners: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    updated_at: Mapped[str] = mapped_column(String(40), default="")


class LotteryPrize(Base):
    """九宫格固定 8 格奖品配置（slot_index 0..7）。"""

    __tablename__ = "lottery_prizes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    slot_index: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(64), default="")
    prize_type: Mapped[str] = mapped_column(String(16), default="empty")
    amount_cents: Mapped[int] = mapped_column(Integer, default=0)
    weight: Mapped[int] = mapped_column(Integer, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    stock_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stock_used: Mapped[int] = mapped_column(Integer, default=0)
    daily_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[str] = mapped_column(String(40), default="")


class LotteryGrant(Base):
    """管理员手动赠送的长期有效抽奖次数（按发放顺序 FIFO 消耗，仅留痕不撤回）。"""

    __tablename__ = "lottery_grants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    count: Mapped[int] = mapped_column(Integer)
    used_count: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str] = mapped_column(String(200), default="")
    operator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[str] = mapped_column(String(40))


class LotteryDraw(Base):
    """玩家抽奖记录与实物核销记录（按商家+玩家+抽奖日+次序唯一防并发）。"""

    __tablename__ = "lottery_draws"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"))
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    lottery_day: Mapped[str] = mapped_column(String(16))
    draw_seq: Mapped[int] = mapped_column(Integer, default=1)
    source: Mapped[str] = mapped_column(String(16), default="game")
    grant_id: Mapped[int | None] = mapped_column(
        ForeignKey("lottery_grants.id"), nullable=True
    )
    games_count: Mapped[int] = mapped_column(Integer, default=0)
    prize_id: Mapped[int | None] = mapped_column(
        ForeignKey("lottery_prizes.id"), nullable=True
    )
    slot_index: Mapped[int] = mapped_column(Integer)
    prize_name: Mapped[str] = mapped_column(String(64))
    prize_type: Mapped[str] = mapped_column(String(16))
    amount_cents: Mapped[int] = mapped_column(Integer, default=0)
    cost_cents: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="fulfilled")
    ledger_entry_id: Mapped[int | None] = mapped_column(
        ForeignKey("ledger.id"), nullable=True
    )
    channel_entry_id: Mapped[int | None] = mapped_column(
        ForeignKey("channel_finance_entries.id"), nullable=True
    )
    operator_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    redeemed_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    redeemed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    redeem_note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[str] = mapped_column(String(40))

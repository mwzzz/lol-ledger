"""接口请求体。业务校验（金额、权限）放在 service 层，这里只做类型约束。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)
    remember: bool = False
    merchant_code: str | None = Field(default=None, max_length=32)


class ChangePasswordIn(BaseModel):
    old_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)


class UserCreateIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)
    display_name: str = Field(default="", max_length=64)
    role: Literal["admin", "staff"] = "staff"
    dividend_rate_percent: int | None = Field(default=None, ge=0, le=100)


class UserUpdateIn(BaseModel):
    display_name: str | None = Field(default=None, max_length=64)
    role: Literal["admin", "staff"] | None = None
    is_active: bool | None = None
    can_edit_ledger_operator: bool | None = None
    can_pay_salary: bool | None = None
    hide_in_dashboard: bool | None = None
    dividend_rate_percent: int | None = Field(default=None, ge=0, le=100)


class PasswordResetIn(BaseModel):
    new_password: str = Field(min_length=1, max_length=128)


class MerchantCreateIn(BaseModel):
    """开发者开通商家。管理员可以同时建，也可以稍后再建。"""

    name: str = Field(min_length=1, max_length=64)
    note: str = Field(default="", max_length=200)
    login_code: str | None = Field(default=None, max_length=32)
    admin_username: str | None = Field(default=None, max_length=64)
    admin_password: str | None = Field(default=None, max_length=128)
    admin_display_name: str = Field(default="", max_length=64)


class MerchantUpdateIn(BaseModel):
    name: str | None = Field(default=None, max_length=64)
    note: str | None = Field(default=None, max_length=200)
    login_code: str | None = Field(default=None, max_length=32)
    status: Literal["active", "disabled"] | None = None


class MerchantPurgeIn(BaseModel):
    """清空商家经营数据。必须原样输入商家名，防止误点。"""

    confirm_name: str = Field(min_length=1, max_length=64)
    note: str = Field(default="", max_length=200)


class MerchantDeleteIn(BaseModel):
    """归档删除已停用商家。必须原样输入商家名，防止误点。"""

    confirm_name: str = Field(min_length=1, max_length=64)


class QueueCreateIn(BaseModel):
    game_id: str = Field(min_length=1, max_length=64)
    note: str = Field(default="", max_length=100)


class QueueStatusIn(BaseModel):
    status: Literal["waiting", "playing", "done", "cancelled"]


class ToolListCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=32)


class ToolItemCreateIn(BaseModel):
    content: str = Field(min_length=1, max_length=64)
    note: str = Field(default="", max_length=100)


class ToolItemUpdateIn(BaseModel):
    content: str | None = Field(default=None, max_length=64)
    note: str | None = Field(default=None, max_length=100)


class ToolMoveIn(BaseModel):
    direction: Literal["up", "down"]


class AiPlayerRef(BaseModel):
    id: int
    game_id: str
    account: str = ""
    deposit_cents: int
    bonus_cents: int = 0
    balance_cents: int
    is_blacklisted: bool = False


class AiCandidateOut(BaseModel):
    player: AiPlayerRef
    score: float


class AiPlayerItemOut(BaseModel):
    raw_name: str
    status: Literal["matched", "ambiguous", "unmatched"]
    confidence: float | None = None
    team: int | None = None
    matched_player: AiPlayerRef | None = None
    candidates: list[AiCandidateOut] = Field(default_factory=list)


class AiRecognizeOut(BaseModel):
    items: list[AiPlayerItemOut]
    count: int
    warnings: list[str] = Field(default_factory=list)
    elapsed_ms: int


class AiMatchRecognizeOut(BaseModel):
    model: str = ""
    winners: list[AiPlayerItemOut]
    losers: list[AiPlayerItemOut]
    warnings: list[str] = Field(default_factory=list)
    elapsed_ms: int


class AiStatusOut(BaseModel):
    enabled: bool
    model: str


class PlayerCreateIn(BaseModel):
    game_id: str = Field(min_length=1, max_length=64)
    nickname: str = Field(default="", max_length=64)
    account: str = Field(default="", max_length=64)
    remark: str = Field(default="", max_length=200)
    is_blacklisted: bool = False
    custom_tea_cents: int | None = Field(default=None, ge=0, le=1000000)


class PlayerUpdateIn(BaseModel):
    game_id: str | None = Field(default=None, max_length=64)
    nickname: str | None = Field(default=None, max_length=64)
    account: str | None = Field(default=None, max_length=64)
    remark: str | None = Field(default=None, max_length=200)
    is_blacklisted: bool | None = None
    custom_tea_cents: int | None = Field(default=None, ge=0, le=1000000)
    checkin_enrolled: bool | None = None


class AmountIn(BaseModel):
    amount_cents: int
    note: str = Field(default="", max_length=200)


class BonusVoidIn(BaseModel):
    note: str = Field(default="", max_length=200)


class LedgerOperatorUpdateIn(BaseModel):
    operator_id: int


class SessionVoidIn(BaseModel):
    note: str = Field(default="", max_length=200)


class SalaryBindIn(BaseModel):
    user_id: int
    player_id: int | None = None
    pay_method: Literal["deposit", "wechat"] = "deposit"


class SalaryPayIn(BaseModel):
    date_from: str | None = Field(default=None, max_length=25)
    date_to: str | None = Field(default=None, max_length=25)
    user_ids: list[int] = Field(min_length=1)
    note: str = Field(default="", max_length=200)


class SalaryVoidIn(BaseModel):
    batch_id: str = Field(min_length=1, max_length=32)
    note: str = Field(default="", max_length=200)


class SalaryQuickLinkIn(BaseModel):
    reset: bool = False


class RechargeCampaignIn(BaseModel):
    threshold_cents: int = Field(gt=0)
    bonus_cents: int = Field(gt=0)


class TransferIn(BaseModel):
    from_player_id: int
    to_player_id: int
    amount_cents: int
    note: str = Field(default="", max_length=200)


class SessionPreviewIn(BaseModel):
    player_ids: list[int] = []
    tea_fee_cents: int = 0


class SessionCreateIn(BaseModel):
    name: str = Field(default="", max_length=64)
    played_at: str | None = None
    note: str = Field(default="", max_length=200)
    tea_fee_cents: int = 0
    player_ids: list[int] = []


class SettlePreviewIn(BaseModel):
    winner_ids: list[int] = []
    loser_ids: list[int] = []
    tea_only_ids: list[int] = []
    skip_tea: bool = False
    external_game_id: str | None = Field(default=None, max_length=64)
    settle_stake_cents: int | None = None
    tea_fee_cents: int | None = None


class SettleCreateIn(BaseModel):
    winner_ids: list[int] = []
    loser_ids: list[int] = []
    tea_only_ids: list[int] = []
    skip_tea: bool = False
    external_game_id: str | None = Field(default=None, max_length=64)
    settle_stake_cents: int | None = None
    tea_fee_cents: int | None = None
    name: str = Field(default="", max_length=64)
    played_at: str | None = None
    note: str = Field(default="", max_length=200)


class MatchLookupListIn(BaseModel):
    nickname: str = Field(min_length=1, max_length=80)
    area_id: int = Field(default=1, ge=1, le=99)
    all_count: int = Field(default=10, ge=1, le=50)
    force_refresh: bool = False


class MatchLookupDetailIn(BaseModel):
    open_id: str = Field(min_length=1, max_length=200)
    game_id: str = Field(min_length=1, max_length=64)
    area_id: int = Field(default=1, ge=1, le=99)
    force_refresh: bool = False


class WorkbenchTableCreateIn(BaseModel):
    name: str = Field(default="", max_length=40)


class WorkbenchTableUpdateIn(BaseModel):
    name: str | None = Field(default=None, max_length=40)
    player_ids: list[int] | None = None


class SettingsUpdateIn(BaseModel):
    last_tea_cents: int | None = None
    deposit_low_cents: int | None = None
    deposit_high_cents: int | None = None
    dividend_rate_percent: int | None = Field(default=None, ge=0, le=100)
    dividend_mode: Literal["percent", "fixed"] | None = None
    dividend_fixed_cents: int | None = Field(default=None, ge=0, le=1_000_000)
    shop_name: str | None = Field(default=None, max_length=64)
    player_portal_enabled: bool | None = None
    settle_mode_enabled: bool | None = None
    settle_stake_cents: int | None = None
    website_url: str | None = Field(default=None, max_length=200)


# ---------------- 小工具：报名名单 ----------------


class RosterTitleUpdateIn(BaseModel):
    title: str = Field(min_length=1, max_length=64)


class RosterColumnIn(BaseModel):
    label: str = Field(min_length=1, max_length=32)


class RosterEntryCreateIn(BaseModel):
    game_id: str = Field(default="", max_length=80)
    rank_text: str = Field(default="", max_length=40)
    role_text: str = Field(default="", max_length=80)
    extra_values: dict[str, str] = Field(default_factory=dict)


class RosterEntryUpdateIn(BaseModel):
    game_id: str | None = Field(default=None, max_length=80)
    rank_text: str | None = Field(default=None, max_length=40)
    role_text: str | None = Field(default=None, max_length=80)
    extra_values: dict[str, str] | None = None


class RosterSortIn(BaseModel):
    by: str = Field(min_length=1, max_length=64)


# ---------------- 频道收支 ----------------


class ChannelFinancePresetIn(BaseModel):
    label: str = Field(min_length=1, max_length=40)
    default_amount_cents: int | None = Field(default=None, gt=0, le=100_000_000)


class ChannelFinanceConfigIn(BaseModel):
    opening_balance_cents: int | None = Field(default=None, ge=-100_000_000, le=100_000_000)
    opening_note: str | None = Field(default=None, max_length=200)
    expense_presets: list[ChannelFinancePresetIn] | None = Field(default=None, max_length=30)
    default_expense_preset: str | None = Field(default=None, max_length=40)


class ChannelFinanceEntryCreateIn(BaseModel):
    kind: Literal["income", "expense"]
    amount_cents: int = Field(gt=0, le=100_000_000)
    occurred_on: str | None = Field(default=None, max_length=16)
    reason: str = Field(min_length=1, max_length=300)
    handler_name: str = Field(default="", max_length=64)


class ChannelFinanceEntryUpdateIn(BaseModel):
    occurred_on: str | None = Field(default=None, max_length=16)
    reason: str | None = Field(default=None, max_length=300)
    handler_name: str | None = Field(default=None, max_length=64)


class ChannelFinanceVoidIn(BaseModel):
    note: str = Field(default="", max_length=200)


# ---------------- 玩家端（自助查账 + 全员 ID 评论墙） ----------------


class PlayerPortalTokenLoginIn(BaseModel):
    token: str = Field(min_length=8, max_length=128)


class PlayerPortalCodeLoginIn(BaseModel):
    game_id: str = Field(min_length=1, max_length=64)
    code: str = Field(min_length=4, max_length=16)


class PlayerCommentCreateIn(BaseModel):
    content: str = Field(min_length=1, max_length=200)
    is_anonymous: bool = False
    parent_id: int | None = None
    reply_to_player_id: int | None = None


# ---------------- 频道签到活动 ----------------


class CheckinMilestoneIn(BaseModel):
    days: int = Field(ge=1, le=365)
    reward_cents: int = Field(gt=0, le=100_000_000)


class CheckinConfigUpdateIn(BaseModel):
    enabled: bool | None = None
    start_date: str | None = Field(default=None, max_length=16)
    reward_operator_id: int | None = None
    milestones: list[CheckinMilestoneIn] | None = Field(default=None, min_length=1, max_length=10)


class CheckinManualIn(BaseModel):
    player_id: int = Field(ge=1)
    checked_on: str | None = Field(default=None, max_length=16)
    note: str = Field(default="", max_length=100)


# ---------------- 玩家自定义分组 ----------------


class PlayerGroupCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=20)
    player_ids: list[int] = Field(default_factory=list)


class PlayerGroupUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=20)
    player_ids: list[int] | None = None


# ---------------- 荣誉榜 ----------------


class HonorConfigUpdateIn(BaseModel):
    enabled: bool | None = None
    public_enabled: bool | None = None
    score_name: str | None = Field(default=None, max_length=16)
    base_score: int | None = Field(default=None, ge=-10000, le=100000)
    win_delta: int | None = Field(default=None, ge=1, le=500)
    loss_delta: int | None = Field(default=None, ge=0, le=500)
    floor_enabled: bool | None = None
    min_score: int | None = Field(default=None, ge=-10000, le=100000)
    min_games: int | None = Field(default=None, ge=1, le=100)
    unicorn_min: int | None = Field(default=None, ge=-10000, le=100000)
    top_min: int | None = Field(default=None, ge=-10000, le=100000)
    middle_min: int | None = Field(default=None, ge=-10000, le=100000)
    low_min: int | None = Field(default=None, ge=-10000, le=100000)
    season_start_date: str | None = Field(default=None, max_length=16)


class HonorReactionIn(BaseModel):
    reaction_type: Literal["worship", "challenge", "cheer"]


class HonorMottoIn(BaseModel):
    motto: str = Field(default="", max_length=40)


class ToolsOrderIn(BaseModel):
    order: list[str] = Field(default_factory=list, max_length=30)


# ---------------- 玩家端幸运抽奖（v46） ----------------


class LotteryConfigUpdateIn(BaseModel):
    enabled: bool | None = None
    min_games: int | None = Field(default=None, ge=1, le=50)
    max_draws_per_day: int | None = Field(default=None, ge=1, le=200)
    reset_hour: int | None = Field(default=None, ge=0, le=23)
    reward_operator_id: int | None = None
    show_probability: bool | None = None
    show_winners: bool | None = None


class LotteryPrizeSlotIn(BaseModel):
    slot_index: int = Field(ge=0, le=7)
    name: str = Field(default="", max_length=24)
    prize_type: Literal["empty", "deposit", "custom"] = "empty"
    amount_cents: int = Field(default=0, ge=0, le=100_000_000)
    weight: int = Field(default=0, ge=0, le=1_000_000)
    enabled: bool = False
    stock_total: int | None = Field(default=None, ge=0, le=1_000_000)
    daily_limit: int | None = Field(default=None, ge=0, le=1_000_000)
    reset_stock_used: bool = False


class LotteryPrizesUpdateIn(BaseModel):
    prizes: list[LotteryPrizeSlotIn] = Field(min_length=8, max_length=8)


class LotteryRedeemIn(BaseModel):
    cost_cents: int = Field(default=0, ge=0, le=100_000_000)
    note: str = Field(default="", max_length=200)


class LotteryGrantCreateIn(BaseModel):
    player_id: int = Field(ge=1)
    count: int = Field(ge=1, le=100)
    note: str = Field(default="", max_length=200)

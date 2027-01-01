"""建表 DDL、版本迁移与种子数据。

结构唯一来源。v2 引入多商家：业务表全部带 merchant_id，唯一索引按商家维度重建。
v3 引入开发者账号：users.is_superadmin + merchants.is_system，并预置一个隐藏的
「平台管理」商家承接超管账号，超管不属于任何门店。
v4 引入现金保管与分红：merchants.custodian_user_id、batches.dividend_rate_percent、
cash_handovers 交接表；同时把手动扣押并入退押金。
v5 引入分红结算：dividend_settlements + dividend_settlement_batches。
v6 引入分红方式：按茶水比例（percent）或每局固定金额（fixed），
batches 增加 dividend_mode / dividend_fixed_cents 快照列。
v7 引入排队登记（queue_entries），v8 取消开班/交班（场次直接统计）。
v9 引入「查战绩」多用户版：zj_users / zj_batches / zj_batch_players /
zj_queries / zj_grants。只新增表，不动任何既有表。
v10 引入「常用名单」小工具；v11 给玩家增加黑名单标记；
v12 引入玩家赠金与充值活动：players.bonus_cents、ledger 现金/赠金拆分、
recharge_campaigns 档位表。
v13 引入「撤销加赠金」：ledger reason 白名单加 bonus_void，新增可空列
reverses_ledger_id 指向被撤销的加赠金流水；仅加宽约束/加列，不动历史数据。
v14 分红幂等从区间去重改为按场次认领（dividend_settlement_sessions）并支持冲销；
仅加表/加可空列 + 回填认领，历史结算金额与区间不动。
v15 引入「发工资」：users.salary_player_id 绑定工资账户，新增 salary_payments 记录
每人每「工资日」的发放（未冲销行里 (merchant,user,wage_date) 唯一，DB 级防重复发）。
v20 引入个人分红比例：users 增加可空列 dividend_rate_percent（0~100 整数，NULL 表示跟随全店默认），
仅加列、非破坏。
v21 引入玩家专属茶水：players 增加可空列 custom_tea_cents（≥0 整数分，NULL 表示跟随本局默认），
仅加列、非破坏。
v22 引入频道收支：新增 channel_finance_configs / channel_finance_entries /
channel_finance_vouchers 三张表，支持发工资自动入账（按工资日去重）与手动收支、凭证图片。
仅加表、非破坏，不回填历史发工资。
v23 引入发工资定向权限：users 增加 can_pay_salary（0/1，默认 0；迁移时对存量门店管理员回填为 1，
以后新建管理员默认关闭，由开发者在平台管理勾选开启）。仅加列、非破坏。
v24 引入玩家端（自助查账单 + 全员 ID 评论墙）：players 增加可空列 portal_token / portal_code，
新增 player_comments 与 player_comment_likes 两张表。仅加列/加表、非破坏。
v25 引入频道签到活动：新增 checkin_configs 与 checkin_rewards 两张表，支持按自然日连续打卡自动发押金并同步记频道支出。仅加表、非破坏。
v26 频道签到改为玩家报名打标制：players 新增 checkin_enrolled（0/1，默认 0）与 checkin_enrolled_on（报名日期），仅已报名玩家从报名当天起算连续打卡。仅加列、非破坏。
v27 引入记账清包模式：sessions/session_players/ledger 扩展清包字段与原因，新增 workbench_tables 多桌工作台。仅加列/加表/加宽约束，非破坏。
v28 引入玩家段位位置维护追踪：players 新增可空列 account_updated_by 与 account_updated_at，历史已填段位位置回填最后编辑/创建人，用于看板按人统计维护数量。仅加列、非破坏。
v29 引入场次战绩图留存：sessions 新增可空列 match_image_path / match_image_mime（文件存 data/session_images/，仅保留 30 天由定时清理脚本删除）。仅加列、非破坏。
v30 引入门店官网地址配置（merchant_settings.website_url）：管理员可在设置中配置并在顶部栏快捷打开，迁移时为「极光电竞」默认回填 https://jg.mwdec25.cn/。仅新增配置行、非破坏。
v31 引入看板操作人汇总隐藏开关：users 增加 hide_in_dashboard（0/1，默认 0；迁移时为存量发薪专用号 gongzi / 显示名「发工资」回填为 1），由开发者在平台管理配置，开启后仅在看板「时段操作人汇总」及发工资名单中隐藏。仅加列、非破坏。
v32 引入纯清包（不扣茶水）开关：sessions 增加 skip_tea（0/1，默认 0）；当 skip_tea=1 时表示本单仅为「纯清包」（仅划转 ±本金、不扣任何茶水含专属茶水、不增加玩家局数、不计入看板场次/分红/签到）。仅加列、非破坏。
v33 发工资支持「微信转账」方式：users 增加 salary_pay_method（'deposit'/'wechat'，默认 'deposit'）；salary_payments 的 player_id 改为可空，新增 pay_method（默认 'deposit'）与 paid_by（可空，回填历史押金流水操作人）。重建 salary_payments 时完整保留历史记录与 ID，非破坏。
v34 默认发薪方式改为微信转账，并支持微信免登快捷发薪链接：users 新增可空唯一列 salary_quick_token，users.salary_pay_method 默认改为 'wechat'，存量未绑定押金账户的账号自动回填为 'wechat'（已绑定账户保持不变）。仅加列/加索引/回填，非破坏。
v35 默认发薪方式回调为加押金：users.salary_pay_method 默认改回 'deposit'，将未绑定押金账户且当前为 'wechat' 的存量账号回调为 'deposit'（已绑定账户保持不变）。仅更新默认值与回填，非破坏。
v38 引入按账号独立的玩家自定义分组表：player_groups / player_group_members。
v39 玩家库回收站支持彻底移出：players 新增可空列 purged_at，用于有历史账本外键的已删除玩家从回收站隐藏且不可恢复，同时保护历史账本与对账完整。仅加列、非破坏。
v40 引入荣誉榜配置表 honor_configs：每商家一行，支持开关、官网公开开关、自定义分数名、固定加减分参数、定级场次、5 档马匹阈值与赛季起算日；积分与胜负由现有 sessions/session_players 动态重算。仅加表、非破坏。
v41 支持删除已停用账号：users 新增可空列 deleted_at，用于有历史外键引用的已停用账号从账号管理列表归档隐藏（零引用账号可直接物理删除），完整保留历史流水与操作人名称。仅加列、非破坏。
v42 引入荣誉榜社区互动：players 新增 honor_motto / honor_motto_updated_at（玩家自定义荣誉宣言，20 字内）；新增 honor_reactions 表记录玩家实名趣味表态（膜拜/约战/加油，按日去重）。仅加列/加表、非破坏。
v43 频道签到支持管理员手动打卡/补卡：新增 checkin_manual_days 表记录管理员手工补记的打卡自然日（不伪造 sessions/流水，不污染分红/荣誉榜），仅加表、非破坏。
v44 支持多商家同名账号：merchants 新增可空唯一短码 login_code（平台保留词 platform，存量极光电竞回填 jg，其余回填 m{id}），users 唯一索引从全局 ux_users_username 重建为按商家局部唯一 ux_users_merchant_username(merchant_id, username) WHERE deleted_at IS NULL（已删除账号释放用户名）。非破坏迁移。
v45 支持归档删除已停用商家：merchants 新增可空列 deleted_at；ux_merchants_name 与 ux_merchants_login_code 重建为 WHERE deleted_at IS NULL 局部唯一索引，删除后隐藏商家并释放名称与编码，保留历史审计记录。非破坏迁移。
v46 引入玩家端幸运抽奖：新增 lottery_configs / lottery_prizes / lottery_draws 三张表（默认关闭、奖池为空、不含赠金，支持现金押金自动入账+记频道支出、实物待核销+核销填成本记支出、总库存与每日限量、按商家+玩家+抽奖日唯一防重复抽）。仅加表、非破坏。
v47 幸运抽奖改为「打几局抽几局（当日有效不跨天）」：lottery_configs 新增可空列 max_draws_per_day（每日次数上限，NULL=不限）；lottery_draws 重建新增 draw_seq 并把唯一约束放宽为 (merchant_id, player_id, lottery_day, draw_seq) 防并发重复扣次。保留全部历史行与 ID，非破坏。
v48 幸运抽奖支持管理员手动赠送长期有效抽奖次数：新增 lottery_grants 表记录赠送与 FIFO 消耗（不做撤回）；lottery_draws 新增 source ('game'/'grant') 与 grant_id 列。纯加表加列、非破坏。

迁移策略：
- 全新库：按 v6 直接建表，写入默认商家、平台商家和默认配置。
- v1 库：先用 SQLite backup API 备份到 data/backups/pre-v2-*.db，
  再在单事务里「旧表改名 → 建 v6 表 → 拷数据 → 删旧表 → 建索引」。
- v2 库：备份到 pre-v3-*.db 加超管/平台商家，再备份到 pre-v4-*.db 加保管/分红。
- v3 库：备份到 pre-v4-*.db，加保管/分红列和交接表，并转换手动扣押。
- v4 库：备份到 pre-v5-*.db，只加分红结算两张表。
- v5 库：备份到 pre-v6-*.db，加班次分红方式/固定金额列，并补上设置项。
- 只做加表 / 加列 / 加索引 / 一次性重建，不删业务列、不改业务名。
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime
from pathlib import Path

from app import db
from app.defaults import (
    DEFAULT_ROSTER_TITLE,
    DEFAULT_TOOL_LISTS,
    JIGUANG_MERCHANT_NAME,
    JIGUANG_ROSTER_TITLE,
    JIGUANG_S2_ROSTER_ENTRIES,
)
from app.timeutil import (
    bound_end_text_safe,
    bound_start_text_safe,
    now_text,
)

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 48
DEFAULT_MERCHANT_NAME = "默认商家"
PLATFORM_MERCHANT_NAME = "平台管理"
DEFAULT_DIVIDEND_RATE = 50
DEFAULT_DIVIDEND_MODE = "percent"
DEFAULT_DIVIDEND_FIXED_CENTS = 0

# v1 里存在的表，迁移时先改名再重建
LEGACY_TABLES: tuple[str, ...] = (
    "settings",
    "audit_logs",
    "ledger",
    "session_players",
    "sessions",
    "batches",
    "players",
    "users",
)

# 按商家存储的配置项。店名统一放 merchants.name，不再进设置表。
SETTING_KEYS: tuple[str, ...] = (
    "last_tea_cents",
    "deposit_low_cents",
    "deposit_high_cents",
    "dividend_rate_percent",
    "dividend_mode",
    "dividend_fixed_cents",
    "player_portal_enabled",
    "settle_mode_enabled",
    "settle_stake_cents",
    "website_url",
)

DEFAULT_SETTINGS: tuple[tuple[str, str], ...] = (
    ("last_tea_cents", "200"),
    ("deposit_low_cents", "3000"),
    ("deposit_high_cents", "6000"),
    ("dividend_rate_percent", "50"),
    ("dividend_mode", "percent"),
    ("dividend_fixed_cents", "0"),
)

CASH_HANDOVER_TABLE = """
CREATE TABLE IF NOT EXISTS cash_handovers (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id         INTEGER NOT NULL REFERENCES merchants(id),
    batch_id            INTEGER NOT NULL REFERENCES batches(id),
    from_user_id        INTEGER NOT NULL REFERENCES users(id),
    deposit_to_user_id  INTEGER NOT NULL REFERENCES users(id),
    tea_to_user_id      INTEGER NOT NULL REFERENCES users(id),
    deposit_cents       INTEGER NOT NULL DEFAULT 0,
    tea_cents           INTEGER NOT NULL DEFAULT 0,
    deposit_method      TEXT    NOT NULL DEFAULT 'wechat',
    tea_method          TEXT    NOT NULL DEFAULT 'wechat',
    note                TEXT    NOT NULL DEFAULT '',
    created_by          INTEGER NOT NULL REFERENCES users(id),
    created_at          TEXT    NOT NULL
)
"""

DIVIDEND_SETTLEMENT_TABLE = """
CREATE TABLE IF NOT EXISTS dividend_settlements (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id           INTEGER NOT NULL REFERENCES merchants(id),
    user_id               INTEGER NOT NULL REFERENCES users(id),
    username_snapshot     TEXT    NOT NULL,
    display_name_snapshot TEXT    NOT NULL DEFAULT '',
    period_start          TEXT    NOT NULL,
    period_end            TEXT    NOT NULL,
    session_count         INTEGER NOT NULL DEFAULT 0,
    player_times          INTEGER NOT NULL DEFAULT 0,
    tea_cents             INTEGER NOT NULL DEFAULT 0,
    dividend_cents        INTEGER NOT NULL DEFAULT 0,
    note                  TEXT    NOT NULL DEFAULT '',
    settled_by            INTEGER NOT NULL REFERENCES users(id),
    created_at            TEXT    NOT NULL,
    voided_at             TEXT,
    voided_by             INTEGER,
    void_note             TEXT    NOT NULL DEFAULT ''
)
"""

# v14 起分红改按场次认领，这张 v5 的班次表已作废：不读、不删，只留作历史。
DIVIDEND_SETTLEMENT_BATCH_TABLE = """
CREATE TABLE IF NOT EXISTS dividend_settlement_batches (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    settlement_id  INTEGER NOT NULL REFERENCES dividend_settlements(id),
    batch_id       INTEGER NOT NULL REFERENCES batches(id),
    user_id        INTEGER NOT NULL REFERENCES users(id),
    merchant_id    INTEGER NOT NULL REFERENCES merchants(id),
    session_count  INTEGER NOT NULL DEFAULT 0,
    player_times   INTEGER NOT NULL DEFAULT 0,
    tea_cents      INTEGER NOT NULL DEFAULT 0,
    dividend_cents INTEGER NOT NULL DEFAULT 0,
    UNIQUE (batch_id, user_id)
)
"""

DIVIDEND_SETTLEMENT_SESSION_TABLE = """
CREATE TABLE IF NOT EXISTS dividend_settlement_sessions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    settlement_id INTEGER NOT NULL REFERENCES dividend_settlements(id),
    session_id    INTEGER NOT NULL REFERENCES sessions(id),
    user_id       INTEGER NOT NULL REFERENCES users(id),
    merchant_id   INTEGER NOT NULL REFERENCES merchants(id),
    tea_cents     INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT    NOT NULL,
    voided_at     TEXT
)
"""

DIVIDEND_CLAIM_INDEX_STATEMENTS: tuple[str, ...] = (
    """
    CREATE UNIQUE INDEX IF NOT EXISTS ux_dss_live_session
        ON dividend_settlement_sessions(session_id) WHERE voided_at IS NULL
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_dss_settlement
        ON dividend_settlement_sessions(settlement_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_dss_merchant_user
        ON dividend_settlement_sessions(merchant_id, user_id, voided_at)
    """,
)

# v15 发工资 / v33 支持微信转账：每人每「工资日」一条未冲销记录，DB 级防重复发
SALARY_PAYMENT_TABLE = """
CREATE TABLE IF NOT EXISTS salary_payments (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id     INTEGER NOT NULL REFERENCES merchants(id),
    user_id         INTEGER NOT NULL REFERENCES users(id),
    player_id       INTEGER REFERENCES players(id),
    pay_method      TEXT    NOT NULL DEFAULT 'deposit'
                            CHECK (pay_method IN ('deposit', 'wechat')),
    amount_cents    INTEGER NOT NULL CHECK (amount_cents > 0),
    wage_date       TEXT    NOT NULL,
    period_start    TEXT    NOT NULL DEFAULT '',
    period_end      TEXT    NOT NULL DEFAULT '',
    batch_id        TEXT    NOT NULL DEFAULT '',
    ledger_entry_id INTEGER REFERENCES ledger(id),
    paid_by         INTEGER REFERENCES users(id),
    note            TEXT    NOT NULL DEFAULT '',
    voided_at       TEXT,
    voided_by       INTEGER REFERENCES users(id),
    created_at      TEXT    NOT NULL
)
"""

PLAYER_GROUP_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS player_groups (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id   INTEGER NOT NULL REFERENCES merchants(id),
        owner_user_id INTEGER NOT NULL REFERENCES users(id),
        name          TEXT    NOT NULL,
        sort_order    INTEGER NOT NULL DEFAULT 0,
        created_at    TEXT    NOT NULL,
        updated_at    TEXT    NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS player_group_members (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id   INTEGER NOT NULL REFERENCES player_groups(id) ON DELETE CASCADE,
        player_id  INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
        created_at TEXT    NOT NULL,
        UNIQUE (group_id, player_id)
    )
    """,
)

PLAYER_GROUP_INDEX_STATEMENTS: tuple[str, ...] = (
    """
    CREATE INDEX IF NOT EXISTS ix_player_groups_owner
        ON player_groups(merchant_id, owner_user_id, sort_order, id)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_player_group_members_player
        ON player_group_members(player_id)
    """,
)

SESSION_EXTERNAL_GAME_INDEX_STATEMENTS: tuple[str, ...] = (
    """
    CREATE INDEX IF NOT EXISTS ix_sessions_external_game
        ON sessions(merchant_id, external_game_id)
        WHERE external_game_id IS NOT NULL
    """,
)

# v44 起启用：依赖 merchants.login_code 与 users.deleted_at，勿放入老迁移共用的 INDEX_STATEMENTS
MERCHANT_LOGIN_CODE_INDEX_STATEMENTS: tuple[str, ...] = (
    """
    CREATE UNIQUE INDEX IF NOT EXISTS ux_merchants_login_code
        ON merchants(login_code) WHERE login_code IS NOT NULL AND login_code != ''
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS ux_users_merchant_username
        ON users(merchant_id, username) WHERE deleted_at IS NULL
    """,
)

# v45 起启用：依赖 merchants.deleted_at，重建为局部唯一索引以释放已归档商家名称与编码
MERCHANT_DELETED_AT_INDEX_STATEMENTS: tuple[str, ...] = (
    """
    CREATE UNIQUE INDEX IF NOT EXISTS ux_merchants_name
        ON merchants(name) WHERE deleted_at IS NULL
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS ux_merchants_login_code
        ON merchants(login_code)
        WHERE login_code IS NOT NULL AND login_code != '' AND deleted_at IS NULL
    """,
)

SALARY_QUICK_INDEX_STATEMENTS: tuple[str, ...] = (
    """
    CREATE UNIQUE INDEX IF NOT EXISTS ux_users_salary_quick_token
        ON users(salary_quick_token) WHERE salary_quick_token IS NOT NULL
    """,
)

SALARY_INDEX_STATEMENTS: tuple[str, ...] = (
    """
    CREATE UNIQUE INDEX IF NOT EXISTS ux_salary_live_per_user_day
        ON salary_payments(merchant_id, user_id, wage_date) WHERE voided_at IS NULL
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_salary_batch
        ON salary_payments(batch_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_salary_merchant_date
        ON salary_payments(merchant_id, wage_date DESC, id DESC)
    """,
)

DIVIDEND_INDEX_STATEMENTS: tuple[str, ...] = (
    """
    CREATE INDEX IF NOT EXISTS ix_settlements_merchant_period
        ON dividend_settlements(merchant_id, period_end DESC, id DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_settlements_user
        ON dividend_settlements(merchant_id, user_id, period_end DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_settlement_batches_settlement
        ON dividend_settlement_batches(settlement_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_settlement_batches_merchant
        ON dividend_settlement_batches(merchant_id, batch_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_settlement_batches_user
        ON dividend_settlement_batches(merchant_id, user_id)
    """,
)

# 小工具：排队登记（v7）
QUEUE_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS queue_entries (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id INTEGER NOT NULL REFERENCES merchants(id),
        game_id     TEXT    NOT NULL,
        note        TEXT    NOT NULL DEFAULT '',
        status      TEXT    NOT NULL DEFAULT 'waiting'
                    CHECK (status IN ('waiting', 'playing', 'done', 'cancelled')),
        operator_id INTEGER REFERENCES users(id),
        created_at  TEXT    NOT NULL,
        called_at   TEXT,
        finished_at TEXT
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_queue_merchant_status
        ON queue_entries(merchant_id, status, created_at)
    """,
)

# 查战绩多用户版（v9）：独立账号 + 批次 + 批次名单 + 用量 + 充值流水。
# 与记账系统完全解耦：zj_users 不关联 merchants/users，只有 zj_grants.operator_id
# 指向记账系统的开发者账号（谁加的次数）。
ZJ_TABLE_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS zj_users (
        id                  INTEGER PRIMARY KEY AUTOINCREMENT,
        username            TEXT    NOT NULL,
        password_hash       TEXT    NOT NULL,
        display_name        TEXT    NOT NULL DEFAULT '',
        note                TEXT    NOT NULL DEFAULT '',
        quota_total         INTEGER NOT NULL DEFAULT 0 CHECK (quota_total >= 0),
        quota_used          INTEGER NOT NULL DEFAULT 0 CHECK (quota_used >= 0),
        is_active           INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
        password_changed_at TEXT    NOT NULL,
        last_login_at       TEXT,
        created_at          TEXT    NOT NULL,
        updated_at          TEXT    NOT NULL,
        CHECK (quota_used <= quota_total)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS zj_batches (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id        INTEGER NOT NULL REFERENCES zj_users(id),
        area_id        INTEGER NOT NULL,
        all_count      INTEGER NOT NULL CHECK (all_count BETWEEN 1 AND 100),
        player_count   INTEGER NOT NULL CHECK (player_count >= 0),
        query_count    INTEGER NOT NULL DEFAULT 0 CHECK (query_count >= 0),
        status         TEXT    NOT NULL DEFAULT 'open'
                       CHECK (status IN ('open', 'closed')),
        created_at     TEXT    NOT NULL,
        expires_at     TEXT    NOT NULL,
        last_query_at  TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS zj_batch_players (
        batch_id INTEGER NOT NULL REFERENCES zj_batches(id) ON DELETE CASCADE,
        seq      INTEGER NOT NULL,
        nickname TEXT    NOT NULL,
        PRIMARY KEY (batch_id, seq)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS zj_queries (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        batch_id   INTEGER NOT NULL REFERENCES zj_batches(id),
        user_id    INTEGER NOT NULL REFERENCES zj_users(id),
        nickname   TEXT    NOT NULL,
        ok         INTEGER NOT NULL DEFAULT 0 CHECK (ok IN (0, 1)),
        err_code   TEXT    NOT NULL DEFAULT '',
        games      INTEGER NOT NULL DEFAULT 0 CHECK (games >= 0),
        ip         TEXT    NOT NULL DEFAULT '',
        created_at TEXT    NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS zj_grants (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id     INTEGER NOT NULL REFERENCES zj_users(id),
        delta       INTEGER NOT NULL,
        quota_after INTEGER NOT NULL CHECK (quota_after >= 0),
        operator_id INTEGER NOT NULL REFERENCES users(id),
        note        TEXT    NOT NULL DEFAULT '',
        created_at  TEXT    NOT NULL
    )
    """,
)

ZJ_INDEX_STATEMENTS: tuple[str, ...] = (
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_zj_users_username ON zj_users(username)",
    "CREATE INDEX IF NOT EXISTS ix_zj_batches_user ON zj_batches(user_id, id DESC)",
    "CREATE INDEX IF NOT EXISTS ix_zj_queries_user ON zj_queries(user_id, created_at DESC, id DESC)",
    "CREATE INDEX IF NOT EXISTS ix_zj_queries_batch ON zj_queries(batch_id, nickname)",
    "CREATE INDEX IF NOT EXISTS ix_zj_grants_user ON zj_grants(user_id, id DESC)",
)

# 迁移与全新安装共用同一份 DDL，顺序固定：先建表，再建索引。
ZJ_STATEMENTS: tuple[str, ...] = ZJ_TABLE_STATEMENTS + ZJ_INDEX_STATEMENTS

# 小工具：常用名单（v10）
TOOL_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS tool_lists (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id INTEGER NOT NULL REFERENCES merchants(id),
        name        TEXT    NOT NULL,
        sort_order  INTEGER NOT NULL DEFAULT 0,
        created_at  TEXT    NOT NULL,
        updated_at  TEXT    NOT NULL
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS ux_tool_lists_name
        ON tool_lists(merchant_id, name)
    """,
    """
    CREATE TABLE IF NOT EXISTS tool_items (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        list_id     INTEGER NOT NULL REFERENCES tool_lists(id) ON DELETE CASCADE,
        merchant_id INTEGER NOT NULL REFERENCES merchants(id),
        content     TEXT    NOT NULL,
        note        TEXT    NOT NULL DEFAULT '',
        sort_order  INTEGER NOT NULL DEFAULT 0,
        created_at  TEXT    NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_tool_items_list
        ON tool_items(list_id, sort_order, id)
    """,
)

# 小工具：报名名单（v19）
ROSTER_STATEMENTS: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS roster_configs (
        merchant_id   INTEGER PRIMARY KEY REFERENCES merchants(id),
        title         TEXT    NOT NULL DEFAULT '{DEFAULT_ROSTER_TITLE}',
        extra_columns TEXT    NOT NULL DEFAULT '[]',
        updated_at    TEXT    NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS roster_entries (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id  INTEGER NOT NULL REFERENCES merchants(id),
        sort_order   INTEGER NOT NULL DEFAULT 0,
        game_id      TEXT    NOT NULL DEFAULT '',
        rank_text    TEXT    NOT NULL DEFAULT '',
        role_text    TEXT    NOT NULL DEFAULT '',
        extra_values TEXT    NOT NULL DEFAULT '{}',
        created_by   INTEGER REFERENCES users(id),
        updated_by   INTEGER REFERENCES users(id),
        created_at   TEXT    NOT NULL,
        updated_at   TEXT    NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_roster_entries_merchant
        ON roster_entries(merchant_id, sort_order, id)
    """,
)

# 玩家赠金与充值活动（v12）、撤销加赠金（v13）、红冲撤回场次（v16）
LEDGER_TABLE_STATEMENT = """
CREATE TABLE IF NOT EXISTS ledger (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id            INTEGER NOT NULL REFERENCES merchants(id),
    player_id              INTEGER NOT NULL REFERENCES players(id),
    batch_id               INTEGER REFERENCES batches(id),
    session_id             INTEGER REFERENCES sessions(id),
    reason                 TEXT    NOT NULL CHECK (reason IN (
                               'normal_deduct', 'manual_deduct', 'refund',
                               'add_deposit', 'transfer_out', 'transfer_in',
                               'add_bonus', 'bonus_void', 'session_void',
                               'settle_win', 'settle_loss', 'settle_void_in', 'settle_void_out')),
    amount_cents           INTEGER NOT NULL,
    balance_before_cents   INTEGER NOT NULL,
    balance_after_cents    INTEGER NOT NULL,
    bonus_amount_cents     INTEGER NOT NULL DEFAULT 0,
    deposit_after_cents    INTEGER NOT NULL,
    bonus_after_cents      INTEGER NOT NULL DEFAULT 0,
    reverses_ledger_id     INTEGER REFERENCES ledger(id),
    counterparty_player_id INTEGER REFERENCES players(id),
    transfer_group_id      TEXT,
    operator_id            INTEGER NOT NULL REFERENCES users(id),
    summary_operator_id    INTEGER REFERENCES users(id),
    note                   TEXT    NOT NULL DEFAULT '',
    created_at             TEXT    NOT NULL,

    CHECK (balance_after_cents = balance_before_cents
           + CASE WHEN reason IN ('add_deposit', 'transfer_in', 'add_bonus', 'session_void', 'settle_win', 'settle_void_in')
                  THEN amount_cents ELSE -amount_cents END),
    CHECK (balance_after_cents = deposit_after_cents + bonus_after_cents),
    CHECK (bonus_after_cents >= 0),
    CHECK (bonus_amount_cents >= 0 AND bonus_amount_cents <= amount_cents),
    CHECK (bonus_amount_cents = 0 OR reason IN ('normal_deduct', 'add_bonus', 'session_void')),
    CHECK (reason != 'add_bonus' OR bonus_amount_cents = amount_cents),
    CHECK ((reason IN ('normal_deduct', 'manual_deduct', 'session_void') AND amount_cents >= 0)
        OR (reason NOT IN ('normal_deduct', 'manual_deduct', 'session_void') AND amount_cents > 0)),
    CHECK ((reason IN ('transfer_out', 'transfer_in')
            AND counterparty_player_id IS NOT NULL
            AND transfer_group_id IS NOT NULL)
        OR reason NOT IN ('transfer_out', 'transfer_in'))
)
"""

RECHARGE_CAMPAIGN_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS recharge_campaigns (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id     INTEGER NOT NULL REFERENCES merchants(id),
        threshold_cents INTEGER NOT NULL CHECK (threshold_cents > 0),
        bonus_cents     INTEGER NOT NULL CHECK (bonus_cents > 0),
        created_at      TEXT    NOT NULL,
        updated_at      TEXT    NOT NULL,
        UNIQUE (merchant_id, threshold_cents)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_recharge_campaigns_merchant
        ON recharge_campaigns(merchant_id, threshold_cents)
    """,
)

# 频道收支（v22）：期初结余配置 + 收支明细（发工资自动入账 / 手动收支） + 凭证图片
CHANNEL_FINANCE_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS channel_finance_configs (
        merchant_id           INTEGER PRIMARY KEY REFERENCES merchants(id),
        opening_balance_cents INTEGER NOT NULL DEFAULT 0,
        opening_note          TEXT    NOT NULL DEFAULT '',
        expense_presets       TEXT    NOT NULL DEFAULT '',
        updated_by            INTEGER REFERENCES users(id),
        updated_at            TEXT    NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS channel_finance_entries (
        id                     INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id            INTEGER NOT NULL REFERENCES merchants(id),
        kind                   TEXT    NOT NULL CHECK (kind IN ('income', 'expense')),
        source                 TEXT    NOT NULL CHECK (source IN ('salary', 'manual')),
        amount_cents           INTEGER NOT NULL CHECK (
                                   (source = 'manual' AND amount_cents > 0)
                                   OR source = 'salary'
                               ),
        occurred_on            TEXT    NOT NULL,
        reason                 TEXT    NOT NULL DEFAULT '',
        handler_name           TEXT    NOT NULL DEFAULT '',
        recorder_id            INTEGER NOT NULL REFERENCES users(id),
        salary_wage_date       TEXT,
        salary_period_start    TEXT    NOT NULL DEFAULT '',
        salary_period_end      TEXT    NOT NULL DEFAULT '',
        salary_tea_cents       INTEGER NOT NULL DEFAULT 0,
        salary_dividend_cents  INTEGER NOT NULL DEFAULT 0,
        created_at             TEXT    NOT NULL,
        updated_at             TEXT    NOT NULL,
        voided_at              TEXT,
        voided_by              INTEGER REFERENCES users(id),
        void_note              TEXT    NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS channel_finance_vouchers (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        entry_id    INTEGER NOT NULL REFERENCES channel_finance_entries(id) ON DELETE CASCADE,
        merchant_id INTEGER NOT NULL REFERENCES merchants(id),
        file_name   TEXT    NOT NULL,
        stored_path TEXT    NOT NULL,
        mime_type   TEXT    NOT NULL,
        size_bytes  INTEGER NOT NULL CHECK (size_bytes > 0),
        created_at  TEXT    NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_cf_entries_merchant_date
        ON channel_finance_entries(merchant_id, occurred_on DESC, id DESC)
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS ux_cf_salary_wage_date_live
        ON channel_finance_entries(merchant_id, salary_wage_date)
        WHERE source = 'salary' AND voided_at IS NULL AND salary_wage_date IS NOT NULL
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_cf_vouchers_entry
        ON channel_finance_vouchers(entry_id, id)
    """,
)

# 玩家端（v24）：玩家评论墙与点赞
PLAYER_PORTAL_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS player_comments (
        id                   INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id          INTEGER NOT NULL REFERENCES merchants(id),
        target_player_id     INTEGER NOT NULL REFERENCES players(id),
        author_player_id     INTEGER NOT NULL REFERENCES players(id),
        parent_id            INTEGER REFERENCES player_comments(id),
        reply_to_player_id   INTEGER REFERENCES players(id),
        content              TEXT    NOT NULL,
        is_anonymous         INTEGER NOT NULL DEFAULT 0 CHECK (is_anonymous IN (0, 1)),
        like_count           INTEGER NOT NULL DEFAULT 0 CHECK (like_count >= 0),
        created_at           TEXT    NOT NULL,
        deleted_at           TEXT,
        deleted_by_user_id   INTEGER REFERENCES users(id),
        deleted_by_player_id INTEGER REFERENCES players(id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS player_comment_likes (
        comment_id  INTEGER NOT NULL REFERENCES player_comments(id) ON DELETE CASCADE,
        player_id   INTEGER NOT NULL REFERENCES players(id),
        merchant_id INTEGER NOT NULL REFERENCES merchants(id),
        created_at  TEXT    NOT NULL,
        PRIMARY KEY (comment_id, player_id)
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS ux_players_portal_token
        ON players(portal_token) WHERE portal_token IS NOT NULL
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_player_comments_target
        ON player_comments(merchant_id, target_player_id, deleted_at, id DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_player_comments_parent
        ON player_comments(parent_id, deleted_at, id ASC)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_player_comments_author_time
        ON player_comments(merchant_id, author_player_id, created_at DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_player_comment_likes_merchant
        ON player_comment_likes(merchant_id, player_id)
    """,
)

# 频道签到活动（v25）：活动配置 + 自动发奖记录（DB 唯一约束防同轮同档重复发奖）
CHECKIN_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS checkin_configs (
        merchant_id        INTEGER PRIMARY KEY REFERENCES merchants(id),
        enabled            INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
        start_date         TEXT    NOT NULL DEFAULT '',
        reward_operator_id INTEGER REFERENCES users(id),
        milestones         TEXT    NOT NULL DEFAULT '',
        updated_by         INTEGER REFERENCES users(id),
        updated_at         TEXT    NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS checkin_rewards (
        id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id        INTEGER NOT NULL REFERENCES merchants(id),
        player_id          INTEGER NOT NULL REFERENCES players(id),
        cycle_start_date   TEXT    NOT NULL,
        milestone_days     INTEGER NOT NULL CHECK (milestone_days > 0),
        reward_cents       INTEGER NOT NULL CHECK (reward_cents > 0),
        achieved_on        TEXT    NOT NULL,
        trigger_session_id INTEGER REFERENCES sessions(id),
        ledger_entry_id    INTEGER REFERENCES ledger(id),
        channel_entry_id   INTEGER REFERENCES channel_finance_entries(id),
        operator_id        INTEGER NOT NULL REFERENCES users(id),
        created_at         TEXT    NOT NULL
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS ux_checkin_rewards_cycle_milestone
        ON checkin_rewards(merchant_id, player_id, cycle_start_date, milestone_days)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_checkin_rewards_merchant_time
        ON checkin_rewards(merchant_id, id DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_checkin_rewards_ledger
        ON checkin_rewards(merchant_id, ledger_entry_id)
    """,
)

# 记账清包模式（v27）：全店共享的开黑桌卡工作台
WORKBENCH_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS workbench_tables (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id INTEGER NOT NULL REFERENCES merchants(id),
        name        TEXT    NOT NULL,
        sort_order  INTEGER NOT NULL DEFAULT 0,
        player_ids  TEXT    NOT NULL DEFAULT '[]',
        updated_by  INTEGER REFERENCES users(id),
        created_at  TEXT    NOT NULL,
        updated_at  TEXT    NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_workbench_tables_merchant
        ON workbench_tables(merchant_id, sort_order, id)
    """,
)

# 频道签到手动打卡/补卡（v43）：记录管理员手工补记的打卡自然日，不伪造对局/流水
CHECKIN_MANUAL_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS checkin_manual_days (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id INTEGER NOT NULL REFERENCES merchants(id),
        player_id   INTEGER NOT NULL REFERENCES players(id),
        checked_on  TEXT    NOT NULL,
        note        TEXT    NOT NULL DEFAULT '',
        operator_id INTEGER NOT NULL REFERENCES users(id),
        created_at  TEXT    NOT NULL,
        UNIQUE (merchant_id, player_id, checked_on)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_checkin_manual_days_merchant_day
        ON checkin_manual_days(merchant_id, checked_on)
    """,
)

# 玩家端幸运抽奖（v46/v47）：默认关闭、8 格固定槽位初始化为空、不含赠金；v47 支持打几局抽几局与可选每日上限
LOTTERY_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS lottery_configs (
        merchant_id        INTEGER PRIMARY KEY REFERENCES merchants(id),
        enabled            INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
        min_games          INTEGER NOT NULL DEFAULT 7 CHECK (min_games >= 1),
        max_draws_per_day  INTEGER CHECK (max_draws_per_day IS NULL OR max_draws_per_day >= 1),
        reset_hour         INTEGER NOT NULL DEFAULT 0 CHECK (reset_hour >= 0 AND reset_hour <= 23),
        reward_operator_id INTEGER REFERENCES users(id),
        show_probability   INTEGER NOT NULL DEFAULT 1 CHECK (show_probability IN (0, 1)),
        show_winners       INTEGER NOT NULL DEFAULT 1 CHECK (show_winners IN (0, 1)),
        updated_by         INTEGER REFERENCES users(id),
        updated_at         TEXT    NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS lottery_prizes (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id  INTEGER NOT NULL REFERENCES merchants(id),
        slot_index   INTEGER NOT NULL CHECK (slot_index >= 0 AND slot_index <= 7),
        name         TEXT    NOT NULL DEFAULT '',
        prize_type   TEXT    NOT NULL DEFAULT 'empty'
                     CHECK (prize_type IN ('empty', 'deposit', 'custom')),
        amount_cents INTEGER NOT NULL DEFAULT 0 CHECK (amount_cents >= 0),
        weight       INTEGER NOT NULL DEFAULT 0 CHECK (weight >= 0),
        enabled      INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
        stock_total  INTEGER CHECK (stock_total IS NULL OR stock_total >= 0),
        stock_used   INTEGER NOT NULL DEFAULT 0 CHECK (stock_used >= 0),
        daily_limit  INTEGER CHECK (daily_limit IS NULL OR daily_limit >= 0),
        updated_at   TEXT    NOT NULL DEFAULT '',
        UNIQUE (merchant_id, slot_index)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_lottery_prizes_merchant_slot
        ON lottery_prizes(merchant_id, slot_index)
    """,
    """
    CREATE TABLE IF NOT EXISTS lottery_grants (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id INTEGER NOT NULL REFERENCES merchants(id),
        player_id   INTEGER NOT NULL REFERENCES players(id),
        count       INTEGER NOT NULL CHECK (count >= 1),
        used_count  INTEGER NOT NULL DEFAULT 0 CHECK (used_count >= 0 AND used_count <= count),
        note        TEXT    NOT NULL DEFAULT '',
        operator_id INTEGER NOT NULL REFERENCES users(id),
        created_at  TEXT    NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_lottery_grants_merchant_time
        ON lottery_grants(merchant_id, id DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_lottery_grants_merchant_player
        ON lottery_grants(merchant_id, player_id, id ASC)
    """,
    """
    CREATE TABLE IF NOT EXISTS lottery_draws (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id      INTEGER NOT NULL REFERENCES merchants(id),
        player_id        INTEGER NOT NULL REFERENCES players(id),
        lottery_day      TEXT    NOT NULL,
        draw_seq         INTEGER NOT NULL DEFAULT 1 CHECK (draw_seq >= 1),
        source           TEXT    NOT NULL DEFAULT 'game' CHECK (source IN ('game', 'grant')),
        grant_id         INTEGER REFERENCES lottery_grants(id),
        games_count      INTEGER NOT NULL DEFAULT 0 CHECK (games_count >= 0),
        prize_id         INTEGER REFERENCES lottery_prizes(id),
        slot_index       INTEGER NOT NULL CHECK (slot_index >= 0 AND slot_index <= 7),
        prize_name       TEXT    NOT NULL,
        prize_type       TEXT    NOT NULL CHECK (prize_type IN ('empty', 'deposit', 'custom')),
        amount_cents     INTEGER NOT NULL DEFAULT 0 CHECK (amount_cents >= 0),
        cost_cents       INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
        status           TEXT    NOT NULL DEFAULT 'fulfilled'
                         CHECK (status IN ('fulfilled', 'pending', 'redeemed')),
        ledger_entry_id  INTEGER REFERENCES ledger(id),
        channel_entry_id INTEGER REFERENCES channel_finance_entries(id),
        operator_id      INTEGER REFERENCES users(id),
        redeemed_at      TEXT,
        redeemed_by      INTEGER REFERENCES users(id),
        redeem_note      TEXT    NOT NULL DEFAULT '',
        created_at       TEXT    NOT NULL,
        UNIQUE (merchant_id, player_id, lottery_day, draw_seq)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_lottery_draws_merchant_time
        ON lottery_draws(merchant_id, id DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_lottery_draws_merchant_day_prize
        ON lottery_draws(merchant_id, lottery_day, prize_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_lottery_draws_ledger
        ON lottery_draws(merchant_id, ledger_entry_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_lottery_draws_merchant_status
        ON lottery_draws(merchant_id, status, id DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_lottery_draws_merchant_player_day
        ON lottery_draws(merchant_id, player_id, lottery_day)
    """,
)

# 荣誉榜（v40）：按商家存储配置；胜负与排位分由有效清包场次动态回放重算
HONOR_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS honor_configs (
        merchant_id       INTEGER PRIMARY KEY REFERENCES merchants(id),
        enabled           INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
        public_enabled    INTEGER NOT NULL DEFAULT 0 CHECK (public_enabled IN (0, 1)),
        score_name        TEXT    NOT NULL DEFAULT '',
        base_score        INTEGER NOT NULL DEFAULT 1000,
        win_delta         INTEGER NOT NULL DEFAULT 25 CHECK (win_delta > 0),
        loss_delta        INTEGER NOT NULL DEFAULT 20 CHECK (loss_delta >= 0),
        floor_enabled     INTEGER NOT NULL DEFAULT 1 CHECK (floor_enabled IN (0, 1)),
        min_score         INTEGER NOT NULL DEFAULT 0,
        min_games         INTEGER NOT NULL DEFAULT 5 CHECK (min_games >= 1),
        unicorn_min       INTEGER NOT NULL DEFAULT 1250,
        top_min           INTEGER NOT NULL DEFAULT 1100,
        middle_min        INTEGER NOT NULL DEFAULT 950,
        low_min           INTEGER NOT NULL DEFAULT 850,
        season_start_date TEXT    NOT NULL DEFAULT '',
        updated_by        INTEGER REFERENCES users(id),
        updated_at        TEXT    NOT NULL DEFAULT ''
    )
    """,
)

# 荣誉榜社区互动（v42）：玩家实名趣味表态（膜拜/约战/加油），按自然日去重
HONOR_COMMUNITY_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS honor_reactions (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id      INTEGER NOT NULL REFERENCES merchants(id),
        target_player_id INTEGER NOT NULL REFERENCES players(id),
        actor_player_id  INTEGER NOT NULL REFERENCES players(id),
        reaction_type    TEXT    NOT NULL
                         CHECK (reaction_type IN ('worship', 'challenge', 'cheer')),
        reacted_on       TEXT    NOT NULL,
        created_at       TEXT    NOT NULL,
        UNIQUE (merchant_id, target_player_id, actor_player_id, reaction_type, reacted_on)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_honor_reactions_target
        ON honor_reactions(merchant_id, target_player_id, reaction_type)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_honor_reactions_actor_day
        ON honor_reactions(merchant_id, actor_player_id, reacted_on)
    """,
)

TABLE_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS merchants (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        name       TEXT    NOT NULL,
        note       TEXT    NOT NULL DEFAULT '',
        status     TEXT    NOT NULL DEFAULT 'active'
                           CHECK (status IN ('active', 'disabled')),
        is_system  INTEGER NOT NULL DEFAULT 0 CHECK (is_system IN (0, 1)),
        login_code TEXT,
        custodian_user_id INTEGER,
        created_at TEXT    NOT NULL,
        updated_at TEXT    NOT NULL,
        deleted_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS users (
        id                  INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id         INTEGER NOT NULL REFERENCES merchants(id),
        username            TEXT    NOT NULL,
        password_hash       TEXT    NOT NULL,
        display_name        TEXT    NOT NULL DEFAULT '',
        role                TEXT    NOT NULL CHECK (role IN ('admin', 'staff')),
        is_active           INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
        is_superadmin       INTEGER NOT NULL DEFAULT 0 CHECK (is_superadmin IN (0, 1)),
        can_edit_ledger_operator INTEGER NOT NULL DEFAULT 0 CHECK (can_edit_ledger_operator IN (0, 1)),
        can_pay_salary      INTEGER NOT NULL DEFAULT 0 CHECK (can_pay_salary IN (0, 1)),
        hide_in_dashboard   INTEGER NOT NULL DEFAULT 0 CHECK (hide_in_dashboard IN (0, 1)),
        salary_player_id    INTEGER REFERENCES players(id),
        salary_pay_method   TEXT    NOT NULL DEFAULT 'deposit'
                                    CHECK (salary_pay_method IN ('deposit', 'wechat')),
        salary_quick_token  TEXT,
        dividend_rate_percent INTEGER CHECK (dividend_rate_percent IS NULL OR (dividend_rate_percent >= 0 AND dividend_rate_percent <= 100)),
        password_changed_at TEXT    NOT NULL,
        last_login_at       TEXT,
        created_at          TEXT    NOT NULL,
        updated_at          TEXT    NOT NULL,
        deleted_at          TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS players (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id   INTEGER NOT NULL REFERENCES merchants(id),
        game_id       TEXT    NOT NULL,
        nickname      TEXT    NOT NULL DEFAULT '',
        account       TEXT    NOT NULL DEFAULT '',
        account_updated_by INTEGER REFERENCES users(id),
        account_updated_at TEXT,
        remark        TEXT    NOT NULL DEFAULT '',
        is_blacklisted INTEGER NOT NULL DEFAULT 0 CHECK (is_blacklisted IN (0, 1)),
        deposit_cents INTEGER NOT NULL DEFAULT 0,
        bonus_cents   INTEGER NOT NULL DEFAULT 0 CHECK (bonus_cents >= 0),
        custom_tea_cents INTEGER CHECK (custom_tea_cents IS NULL OR custom_tea_cents >= 0),
        portal_token  TEXT,
        portal_code   TEXT,
        honor_motto   TEXT    NOT NULL DEFAULT '',
        honor_motto_updated_at TEXT,
        checkin_enrolled INTEGER NOT NULL DEFAULT 0 CHECK (checkin_enrolled IN (0, 1)),
        checkin_enrolled_on TEXT,
        games_played  INTEGER NOT NULL DEFAULT 0 CHECK (games_played >= 0),
        creator_id    INTEGER NOT NULL REFERENCES users(id),
        created_at    TEXT    NOT NULL,
        updated_at    TEXT    NOT NULL,
        deleted_at    TEXT,
        purged_at     TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS batches (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id INTEGER NOT NULL REFERENCES merchants(id),
        label       TEXT    NOT NULL DEFAULT '',
        note        TEXT    NOT NULL DEFAULT '',
        status      TEXT    NOT NULL CHECK (status IN ('open', 'closed')),
        opened_by   INTEGER NOT NULL REFERENCES users(id),
        opened_at   TEXT    NOT NULL,
        closed_by   INTEGER REFERENCES users(id),
        closed_at   TEXT,
        session_count            INTEGER,
        player_times             INTEGER,
        tea_total_cents          INTEGER,
        add_total_cents          INTEGER,
        refund_total_cents       INTEGER,
        deduct_total_cents       INTEGER,
        transfer_out_total_cents INTEGER,
        transfer_count           INTEGER,
        net_change_cents         INTEGER,
        deposit_total_cents      INTEGER,
        dividend_rate_percent    INTEGER NOT NULL DEFAULT 50,
        dividend_mode            TEXT    NOT NULL DEFAULT 'percent'
                                 CHECK (dividend_mode IN ('percent', 'fixed')),
        dividend_fixed_cents     INTEGER NOT NULL DEFAULT 0,
        CHECK ((status = 'open' AND closed_at IS NULL AND closed_by IS NULL)
            OR (status = 'closed' AND closed_at IS NOT NULL AND closed_by IS NOT NULL))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sessions (
        id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id        INTEGER NOT NULL REFERENCES merchants(id),
        name               TEXT    NOT NULL DEFAULT '',
        played_at          TEXT    NOT NULL,
        tea_fee_cents      INTEGER NOT NULL CHECK (tea_fee_cents >= 0),
        mode               TEXT    NOT NULL DEFAULT 'normal' CHECK (mode IN ('normal', 'settle')),
        settle_stake_cents INTEGER NOT NULL DEFAULT 0 CHECK (settle_stake_cents >= 0),
        skip_tea           INTEGER NOT NULL DEFAULT 0 CHECK (skip_tea IN (0, 1)),
        match_image_path   TEXT,
        match_image_mime   TEXT,
        external_game_id   TEXT,
        note               TEXT    NOT NULL DEFAULT '',
        operator_id        INTEGER NOT NULL REFERENCES users(id),
        player_count       INTEGER NOT NULL DEFAULT 0,
        created_at         TEXT    NOT NULL,
        voided_at          TEXT,
        voided_by          INTEGER REFERENCES users(id),
        void_note          TEXT    NOT NULL DEFAULT ''
    )
    """,
    LEDGER_TABLE_STATEMENT,
    """
    CREATE TABLE IF NOT EXISTS session_players (
        id                   INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id           INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        player_id            INTEGER NOT NULL REFERENCES players(id),
        tea_fee_cents        INTEGER NOT NULL CHECK (tea_fee_cents >= 0),
        balance_before_cents INTEGER NOT NULL,
        balance_after_cents  INTEGER NOT NULL,
        ledger_id            INTEGER REFERENCES ledger(id),
        side                 TEXT    NOT NULL DEFAULT '' CHECK (side IN ('', 'win', 'loss')),
        settle_cents         INTEGER NOT NULL DEFAULT 0,
        settle_ledger_id     INTEGER REFERENCES ledger(id),
        UNIQUE (session_id, player_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS merchant_settings (
        merchant_id INTEGER NOT NULL REFERENCES merchants(id),
        key         TEXT    NOT NULL,
        value       TEXT    NOT NULL,
        updated_at  TEXT    NOT NULL,
        updated_by  INTEGER REFERENCES users(id),
        PRIMARY KEY (merchant_id, key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_logs (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        merchant_id INTEGER REFERENCES merchants(id),
        user_id     INTEGER REFERENCES users(id),
        action      TEXT    NOT NULL,
        target_type TEXT,
        target_id   TEXT,
        detail      TEXT    NOT NULL DEFAULT '',
        ip          TEXT    NOT NULL DEFAULT '',
        created_at  TEXT    NOT NULL
    )
    """,
    CASH_HANDOVER_TABLE,
    DIVIDEND_SETTLEMENT_TABLE,
    DIVIDEND_SETTLEMENT_BATCH_TABLE,
    DIVIDEND_SETTLEMENT_SESSION_TABLE,
    SALARY_PAYMENT_TABLE,
    *QUEUE_STATEMENTS,
    *TOOL_STATEMENTS,
    *ROSTER_STATEMENTS,
    *RECHARGE_CAMPAIGN_STATEMENTS,
    *CHANNEL_FINANCE_STATEMENTS,
    *PLAYER_PORTAL_STATEMENTS,
    *CHECKIN_STATEMENTS,
    *CHECKIN_MANUAL_STATEMENTS,
    *WORKBENCH_STATEMENTS,
    *HONOR_STATEMENTS,
    *HONOR_COMMUNITY_STATEMENTS,
    *LOTTERY_STATEMENTS,
)

INDEX_STATEMENTS: tuple[str, ...] = (
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_merchants_name ON merchants(name)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_merchants_system ON merchants(is_system) WHERE is_system = 1",
    "CREATE INDEX IF NOT EXISTS ix_users_merchant ON users(merchant_id)",
    """
    CREATE UNIQUE INDEX IF NOT EXISTS ux_players_game_id_alive
        ON players(merchant_id, game_id) WHERE deleted_at IS NULL
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_players_sort
        ON players(merchant_id, deleted_at, games_played DESC, game_id)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_players_deposit
        ON players(merchant_id, deleted_at, deposit_cents DESC)
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS ux_batches_single_open
        ON batches(merchant_id) WHERE status = 'open'
    """,
    "CREATE INDEX IF NOT EXISTS ix_batches_opened ON batches(merchant_id, opened_at DESC, id DESC)",
    "CREATE INDEX IF NOT EXISTS ix_sessions_played ON sessions(merchant_id, played_at DESC, id DESC)",
    """
    CREATE INDEX IF NOT EXISTS ix_sessions_operator
        ON sessions(merchant_id, operator_id, played_at)
    """,
    """
    CREATE INDEX IF NOT EXISTS ix_session_players_player
        ON session_players(player_id, id DESC)
    """,
    "CREATE INDEX IF NOT EXISTS ix_ledger_player ON ledger(merchant_id, player_id, id DESC)",
    "CREATE INDEX IF NOT EXISTS ix_ledger_batch ON ledger(merchant_id, batch_id, id DESC)",
    "CREATE INDEX IF NOT EXISTS ix_ledger_session ON ledger(session_id)",
    "CREATE INDEX IF NOT EXISTS ix_ledger_created ON ledger(merchant_id, created_at DESC, id DESC)",
    "CREATE INDEX IF NOT EXISTS ix_ledger_transfer ON ledger(transfer_group_id)",
    """
    CREATE INDEX IF NOT EXISTS ix_ledger_reason_time
        ON ledger(merchant_id, reason, created_at DESC)
    """,
    "CREATE INDEX IF NOT EXISTS ix_audit_created ON audit_logs(merchant_id, created_at DESC, id DESC)",
)

HANDOVER_INDEX_STATEMENTS: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS ix_handovers_batch ON cash_handovers(batch_id)",
    """
    CREATE INDEX IF NOT EXISTS ix_handovers_merchant_time
        ON cash_handovers(merchant_id, created_at DESC, id DESC)
    """,
)

# v1 → v2 的数据搬运。全部按显式列名复制，merchant_id 统一填默认商家。
COPY_STATEMENTS: tuple[tuple[str, str], ...] = (
    (
        "users",
        """
        INSERT INTO users (id, merchant_id, username, password_hash, display_name,
                           role, is_active, password_changed_at, last_login_at,
                           created_at, updated_at)
        SELECT id, :mid, username, password_hash, display_name, role, is_active,
               password_changed_at, last_login_at, created_at, updated_at
        FROM users__old
        """,
    ),
    (
        "players",
        """
        INSERT INTO players (id, merchant_id, game_id, nickname, account, remark,
                             deposit_cents, games_played, creator_id, created_at,
                             updated_at, deleted_at)
        SELECT id, :mid, game_id, nickname, account, remark, deposit_cents,
               games_played, creator_id, created_at, updated_at, deleted_at
        FROM players__old
        """,
    ),
    (
        "batches",
        """
        INSERT INTO batches (id, merchant_id, label, note, status, opened_by,
                             opened_at, closed_by, closed_at, session_count,
                             player_times, tea_total_cents, add_total_cents,
                             refund_total_cents, deduct_total_cents,
                             transfer_out_total_cents, transfer_count,
                             net_change_cents, deposit_total_cents)
        SELECT id, :mid, label, note, status, opened_by, opened_at, closed_by,
               closed_at, session_count, player_times, tea_total_cents,
               add_total_cents, refund_total_cents, deduct_total_cents,
               transfer_out_total_cents, transfer_count, net_change_cents,
               deposit_total_cents
        FROM batches__old
        """,
    ),
    (
        "sessions",
        """
        INSERT INTO sessions (id, merchant_id, name, played_at,
                              tea_fee_cents, note, operator_id, player_count, created_at)
        SELECT id, :mid, name, played_at, tea_fee_cents, note,
               operator_id, player_count, created_at
        FROM sessions__old
        """,
    ),
    (
        "ledger",
        """
        INSERT INTO ledger (id, merchant_id, player_id, batch_id, session_id, reason,
                            amount_cents, balance_before_cents, balance_after_cents,
                            bonus_amount_cents, deposit_after_cents, bonus_after_cents,
                            counterparty_player_id, transfer_group_id, operator_id,
                            note, created_at)
        SELECT id, :mid, player_id, NULL, NULL, reason, amount_cents,
               balance_before_cents, balance_after_cents,
               0, balance_after_cents, 0,
               counterparty_player_id, transfer_group_id, operator_id, note, created_at
        FROM ledger__old
        """,
    ),
    (
        "session_players",
        """
        INSERT INTO session_players (id, session_id, player_id, tea_fee_cents,
                                     balance_before_cents, balance_after_cents, ledger_id)
        SELECT id, session_id, player_id, tea_fee_cents, balance_before_cents,
               balance_after_cents, ledger_id
        FROM session_players__old
        """,
    ),
    (
        "audit_logs",
        """
        INSERT INTO audit_logs (id, merchant_id, user_id, action, target_type,
                                target_id, detail, ip, created_at)
        SELECT id, :mid, user_id, action, target_type, target_id, detail, ip, created_at
        FROM audit_logs__old
        """,
    ),
)


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def _rollback(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("ROLLBACK")
    except sqlite3.Error:  # pragma: no cover - 事务可能已结束
        pass


def _assert_foreign_keys(conn: sqlite3.Connection) -> None:
    rows = conn.execute("PRAGMA foreign_key_check").fetchall()
    if rows:
        raise RuntimeError(f"外键校验失败：{rows[:5]}")


def _column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f'PRAGMA table_info("{table}")').fetchall()
    return any(row[1] == column for row in rows)


def _insert_merchant(
    conn: sqlite3.Connection,
    name: str,
    note: str = "",
    is_system: int = 0,
    login_code: str | None = None,
) -> int:
    stamp = now_text()
    if _column_exists(conn, "merchants", "login_code"):
        cursor = conn.execute(
            "INSERT INTO merchants (name, note, status, is_system, login_code, created_at, updated_at) "
            "VALUES (?, ?, 'active', ?, ?, ?, ?)",
            (name, note, int(is_system), login_code, stamp, stamp),
        )
    else:
        cursor = conn.execute(
            "INSERT INTO merchants (name, note, status, is_system, created_at, updated_at) "
            "VALUES (?, ?, 'active', ?, ?, ?)",
            (name, note, int(is_system), stamp, stamp),
        )
    return int(cursor.lastrowid or 0)


def _ensure_platform_merchant(conn: sqlite3.Connection) -> int:
    """平台商家只用于挂开发者账号，不参与门店经营，也不出现在商家列表里。"""
    row = conn.execute("SELECT id FROM merchants WHERE is_system = 1").fetchone()
    if row is not None:
        return int(row[0])
    name = PLATFORM_MERCHANT_NAME
    suffix = 2
    while conn.execute("SELECT 1 FROM merchants WHERE name = ?", (name,)).fetchone():
        name = f"{PLATFORM_MERCHANT_NAME}{suffix}"
        suffix += 1
    return _insert_merchant(
        conn,
        name,
        "开发者账号专属系统商家，不参与门店经营",
        is_system=1,
        login_code="platform",
    )


def _backfill_merchant_login_codes(conn: sqlite3.Connection) -> None:
    """给存量商家回填唯一 login_code：系统商家=platform，极光电竞=jg，其余=m{id}。"""
    existing_rows = conn.execute(
        "SELECT id, name, is_system, login_code FROM merchants ORDER BY id"
    ).fetchall()
    used: set[str] = {
        str(row[3]).strip().lower()
        for row in existing_rows
        if row[3] is not None and str(row[3]).strip()
    }
    # 1) 先给系统商家预留 platform
    for mid, _name, is_system, code in existing_rows:
        if int(is_system or 0) != 1:
            continue
        if code and str(code).strip():
            continue
        candidate = "platform"
        suffix = 2
        while candidate in used:
            candidate = f"platform-{suffix}"
            suffix += 1
        conn.execute(
            "UPDATE merchants SET login_code = ? WHERE id = ?",
            (candidate, mid),
        )
        used.add(candidate)
    # 2) 再给业务商家补短码
    for mid, name, is_system, code in existing_rows:
        if int(is_system or 0) == 1:
            continue
        if code and str(code).strip():
            continue
        base = "jg" if str(name or "").strip() == JIGUANG_MERCHANT_NAME else f"m{mid}"
        candidate = base
        suffix = 2
        while candidate in used or candidate == "platform":
            candidate = f"m{mid}-{suffix}"
            suffix += 1
        conn.execute(
            "UPDATE merchants SET login_code = ? WHERE id = ?",
            (candidate, mid),
        )
        used.add(candidate)


def _seed_settings(conn: sqlite3.Connection, merchant_id: int) -> None:
    stamp = now_text()
    for key, value in DEFAULT_SETTINGS:
        conn.execute(
            "INSERT OR IGNORE INTO merchant_settings "
            "(merchant_id, key, value, updated_at) VALUES (?, ?, ?, ?)",
            (merchant_id, key, value, stamp),
        )


def _backup(conn: sqlite3.Connection, db_path: Path, label: str) -> Path:
    """迁移前整库备份。WAL 模式下必须走 backup API，不能直接 cp。"""
    folder = db_path.parent / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target_path = folder / f"{label}-{stamp}.db"
    target = sqlite3.connect(str(target_path))
    try:
        with target:
            conn.backup(target)
        result = target.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise RuntimeError(f"迁移前备份完整性检查失败：{result}")
    finally:
        target.close()
    return target_path


def _legacy_shop_name(conn: sqlite3.Connection) -> str:
    if not _table_exists(conn, "settings"):
        return ""
    row = conn.execute(
        "SELECT value FROM settings WHERE key = 'shop_name'"
    ).fetchone()
    return (row[0] or "").strip() if row else ""


def _copy_settings(conn: sqlite3.Connection, merchant_id: int) -> None:
    if not _table_exists(conn, "settings__old"):
        return
    stamp = now_text()
    placeholders = ",".join("?" for _ in SETTING_KEYS)
    rows = conn.execute(
        f"SELECT key, value FROM settings__old WHERE key IN ({placeholders})",
        SETTING_KEYS,
    ).fetchall()
    for key, value in rows:
        conn.execute(
            "INSERT OR REPLACE INTO merchant_settings "
            "(merchant_id, key, value, updated_at) VALUES (?, ?, ?, ?)",
            (merchant_id, key, value, stamp),
        )


def _seed_dividend_rate(conn: sqlite3.Connection) -> None:
    stamp = now_text()
    conn.execute(
        "INSERT OR IGNORE INTO merchant_settings (merchant_id, key, value, updated_at) "
        "SELECT id, 'dividend_rate_percent', ?, ? FROM merchants WHERE is_system = 0",
        (str(DEFAULT_DIVIDEND_RATE), stamp),
    )


def _seed_dividend_mode(conn: sqlite3.Connection) -> None:
    """v6：老商家默认按比例分红，固定金额 0，行为与升级前一致。"""
    stamp = now_text()
    conn.execute(
        "INSERT OR IGNORE INTO merchant_settings (merchant_id, key, value, updated_at) "
        "SELECT id, 'dividend_mode', ?, ? FROM merchants WHERE is_system = 0",
        (DEFAULT_DIVIDEND_MODE, stamp),
    )
    conn.execute(
        "INSERT OR IGNORE INTO merchant_settings (merchant_id, key, value, updated_at) "
        "SELECT id, 'dividend_fixed_cents', ?, ? FROM merchants WHERE is_system = 0",
        (str(DEFAULT_DIVIDEND_FIXED_CENTS), stamp),
    )


def _set_initial_custodians(conn: sqlite3.Connection) -> None:
    """老库没有交接记录：有进行中班次就给开班人，否则给第一个启用的管理员。"""
    conn.execute(
        """
        UPDATE merchants
        SET custodian_user_id = COALESCE(
            (SELECT b.opened_by FROM batches b
              WHERE b.merchant_id = merchants.id AND b.status = 'open'
              ORDER BY b.id DESC LIMIT 1),
            (SELECT u.id FROM users u
              WHERE u.merchant_id = merchants.id
                AND u.role = 'admin' AND u.is_active = 1 AND u.is_superadmin = 0
              ORDER BY u.id LIMIT 1)
        )
        WHERE is_system = 0 AND custodian_user_id IS NULL
        """
    )


def _convert_manual_deduct(conn: sqlite3.Connection) -> None:
    """手动扣押并入退押金：金额与余额方向完全一致，顺便修正已关班快照。"""
    conn.execute(
        "UPDATE ledger SET reason = 'refund' "
        "WHERE reason = 'manual_deduct' AND amount_cents > 0"
    )
    conn.execute(
        """
        UPDATE batches
        SET refund_total_cents = COALESCE(refund_total_cents, 0) + COALESCE(deduct_total_cents, 0),
            deduct_total_cents = 0
        WHERE status = 'closed' AND COALESCE(deduct_total_cents, 0) > 0
        """
    )


def _create_fresh(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        for statement in TABLE_STATEMENTS:
            conn.execute(statement)
        merchant_id = _insert_merchant(conn, DEFAULT_MERCHANT_NAME, login_code="m1")
        _seed_settings(conn, merchant_id)
        _seed_tool_lists(conn)
        _seed_jiguang_roster(conn)
        platform_id = _ensure_platform_merchant(conn)
        for statement in (
            INDEX_STATEMENTS
            + HANDOVER_INDEX_STATEMENTS
            + DIVIDEND_INDEX_STATEMENTS
            + DIVIDEND_CLAIM_INDEX_STATEMENTS
            + SALARY_INDEX_STATEMENTS
            + SALARY_QUICK_INDEX_STATEMENTS
            + SESSION_EXTERNAL_GAME_INDEX_STATEMENTS
            + MERCHANT_LOGIN_CODE_INDEX_STATEMENTS
        ):
            conn.execute(statement)
        conn.execute("DROP INDEX IF EXISTS ux_merchants_name")
        conn.execute("DROP INDEX IF EXISTS ux_merchants_login_code")
        for statement in MERCHANT_DELETED_AT_INDEX_STATEMENTS:
            conn.execute(statement)
        for statement in PLAYER_GROUP_STATEMENTS + PLAYER_GROUP_INDEX_STATEMENTS:
            conn.execute(statement)
        for statement in ZJ_STATEMENTS:
            conn.execute(statement)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info(
            "已初始化 v%s 结构，默认商家 id=%s，平台商家 id=%s",
            SCHEMA_VERSION,
            merchant_id,
            platform_id,
        )
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v1(conn: sqlite3.Connection, db_path: Path) -> None:
    backup = _backup(conn, db_path, "pre-v2")
    logger.info("迁移前已备份：%s", backup)

    default_name = _legacy_shop_name(conn) or DEFAULT_MERCHANT_NAME
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        for table in LEGACY_TABLES:
            if _table_exists(conn, table):
                conn.execute(f'ALTER TABLE "{table}" RENAME TO "{table}__old"')

        for statement in TABLE_STATEMENTS:
            conn.execute(statement)

        merchant_id = _insert_merchant(conn, default_name)
        for table, statement in COPY_STATEMENTS:
            if _table_exists(conn, f"{table}__old"):
                conn.execute(statement, {"mid": merchant_id})
        _seed_settings(conn, merchant_id)
        _copy_settings(conn, merchant_id)

        for table in LEGACY_TABLES:
            if _table_exists(conn, f"{table}__old"):
                conn.execute(f'DROP TABLE "{table}__old"')

        _ensure_platform_merchant(conn)
        _backfill_merchant_login_codes(conn)
        _seed_dividend_rate(conn)
        _set_initial_custodians(conn)
        _convert_manual_deduct(conn)

        # v8 起取消班次：清空场次/班次历史，押金流水保留但断开关联
        conn.execute("DELETE FROM session_players")
        conn.execute("DELETE FROM sessions")
        conn.execute("DELETE FROM cash_handovers")
        conn.execute("DELETE FROM dividend_settlement_batches")
        conn.execute("DELETE FROM dividend_settlements")
        conn.execute("UPDATE ledger SET session_id = NULL, batch_id = NULL")
        conn.execute("DELETE FROM batches")

        for statement in (
            INDEX_STATEMENTS
            + HANDOVER_INDEX_STATEMENTS
            + DIVIDEND_INDEX_STATEMENTS
            + DIVIDEND_CLAIM_INDEX_STATEMENTS
            + SALARY_INDEX_STATEMENTS
            + SALARY_QUICK_INDEX_STATEMENTS
            + SESSION_EXTERNAL_GAME_INDEX_STATEMENTS
            + MERCHANT_LOGIN_CODE_INDEX_STATEMENTS
        ):
            conn.execute(statement)
        conn.execute("DROP INDEX IF EXISTS ux_merchants_name")
        conn.execute("DROP INDEX IF EXISTS ux_merchants_login_code")
        for statement in MERCHANT_DELETED_AT_INDEX_STATEMENTS:
            conn.execute(statement)
        for statement in PLAYER_GROUP_STATEMENTS + PLAYER_GROUP_INDEX_STATEMENTS:
            conn.execute(statement)
        for statement in ZJ_STATEMENTS:
            conn.execute(statement)
        _seed_jiguang_roster(conn)

        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info(
            "v1 → v%s 迁移完成，默认商家 %s（id=%s）", SCHEMA_VERSION, default_name, merchant_id
        )
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v2_to_v3(conn: sqlite3.Connection, db_path: Path) -> None:
    """v2 → v3：加超管标记列，预置平台商家。只加列，不动业务数据。"""
    backup = _backup(conn, db_path, "pre-v3")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "merchants", "is_system"):
            conn.execute(
                "ALTER TABLE merchants ADD COLUMN is_system INTEGER NOT NULL DEFAULT 0"
            )
        if not _column_exists(conn, "users", "is_superadmin"):
            conn.execute(
                "ALTER TABLE users ADD COLUMN is_superadmin INTEGER NOT NULL DEFAULT 0"
            )
        platform_id = _ensure_platform_merchant(conn)
        for statement in INDEX_STATEMENTS:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 3")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v2 → v3 迁移完成，平台商家 id=%s", platform_id)
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v3_to_v4(conn: sqlite3.Connection, db_path: Path) -> None:
    """v3 → v4：保管人、交班交接记录、分红比例，并把手动扣押并入退押金。"""
    backup = _backup(conn, db_path, "pre-v4")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "merchants", "custodian_user_id"):
            conn.execute("ALTER TABLE merchants ADD COLUMN custodian_user_id INTEGER")
        if not _column_exists(conn, "batches", "dividend_rate_percent"):
            conn.execute(
                "ALTER TABLE batches ADD COLUMN dividend_rate_percent INTEGER NOT NULL DEFAULT 50"
            )
        conn.execute(CASH_HANDOVER_TABLE)
        _seed_dividend_rate(conn)
        _set_initial_custodians(conn)
        _convert_manual_deduct(conn)
        for statement in HANDOVER_INDEX_STATEMENTS:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 4")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v3 → v4 迁移完成：交接表、保管人、分红比例就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v4_to_v5(conn: sqlite3.Connection, db_path: Path) -> None:
    """v4 → v5：只新增分红结算表和索引，不动现有业务数据。"""
    backup = _backup(conn, db_path, "pre-v5")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(DIVIDEND_SETTLEMENT_TABLE)
        conn.execute(DIVIDEND_SETTLEMENT_BATCH_TABLE)
        for statement in DIVIDEND_INDEX_STATEMENTS:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 5")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v4 → v5 迁移完成：分红结算表就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v5_to_v6(conn: sqlite3.Connection, db_path: Path) -> None:
    """v5 → v6：分红方式（比例/每局固定）与固定金额，班次存快照。"""
    backup = _backup(conn, db_path, "pre-v6")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "batches", "dividend_mode"):
            conn.execute(
                "ALTER TABLE batches ADD COLUMN dividend_mode TEXT NOT NULL DEFAULT 'percent'"
            )
        if not _column_exists(conn, "batches", "dividend_fixed_cents"):
            conn.execute(
                "ALTER TABLE batches ADD COLUMN dividend_fixed_cents INTEGER NOT NULL DEFAULT 0"
            )
        _seed_dividend_mode(conn)
        conn.execute("PRAGMA user_version = 6")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v5 → v6 迁移完成：分红方式与固定金额就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v6_to_v7(conn: sqlite3.Connection, db_path: Path) -> None:
    """v6 → v7：新增排队登记表（小工具 → 排队登记）。"""
    backup = _backup(conn, db_path, "pre-v7")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        for statement in QUEUE_STATEMENTS:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 7")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v6 → v7 迁移完成：排队登记表就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v7_to_v8(conn: sqlite3.Connection, db_path: Path) -> None:
    """v7 → v8：取消开班/交班。

    - 场次不再归属班次（重建 sessions 表，去掉 batch_id）
    - 清空班次、现金交接、分红结算历史（按约定重来，玩家和押金流水保留）
    - 押金流水保留，但解除与班次/场次的关联
    """
    backup = _backup(conn, db_path, "pre-v8")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM session_players")
        conn.execute("DELETE FROM dividend_settlement_batches")
        conn.execute("DELETE FROM dividend_settlements")
        conn.execute("DELETE FROM cash_handovers")

        # 重建 ledger：保留全部流水，但断开 batch/session 关联，
        # 并去掉「normal_deduct 必须带 session_id」的历史约束。
        conn.execute(
            """
            CREATE TABLE ledger__new (
                id                     INTEGER PRIMARY KEY AUTOINCREMENT,
                merchant_id            INTEGER NOT NULL REFERENCES merchants(id),
                player_id              INTEGER NOT NULL REFERENCES players(id),
                batch_id               INTEGER REFERENCES batches(id),
                session_id             INTEGER REFERENCES sessions(id),
                reason                 TEXT    NOT NULL CHECK (reason IN (
                                           'normal_deduct', 'manual_deduct', 'refund',
                                           'add_deposit', 'transfer_out', 'transfer_in')),
                amount_cents           INTEGER NOT NULL,
                balance_before_cents   INTEGER NOT NULL,
                balance_after_cents    INTEGER NOT NULL,
                counterparty_player_id INTEGER REFERENCES players(id),
                transfer_group_id      TEXT,
                operator_id            INTEGER NOT NULL REFERENCES users(id),
                note                   TEXT    NOT NULL DEFAULT '',
                created_at             TEXT    NOT NULL,

                CHECK (balance_after_cents = balance_before_cents
                       + CASE WHEN reason IN ('add_deposit', 'transfer_in') THEN amount_cents
                              ELSE -amount_cents END),
                CHECK ((reason IN ('normal_deduct', 'manual_deduct') AND amount_cents >= 0)
                    OR (reason NOT IN ('normal_deduct', 'manual_deduct') AND amount_cents > 0)),
                CHECK ((reason IN ('transfer_out', 'transfer_in')
                        AND counterparty_player_id IS NOT NULL
                        AND transfer_group_id IS NOT NULL)
                    OR reason NOT IN ('transfer_out', 'transfer_in'))
            )
            """
        )
        conn.execute(
            """
            INSERT INTO ledger__new (id, merchant_id, player_id, batch_id, session_id, reason,
                                     amount_cents, balance_before_cents, balance_after_cents,
                                     counterparty_player_id, transfer_group_id, operator_id,
                                     note, created_at)
            SELECT id, merchant_id, player_id, NULL, NULL, reason,
                   amount_cents, balance_before_cents, balance_after_cents,
                   counterparty_player_id, transfer_group_id, operator_id,
                   note, created_at
            FROM ledger
            """
        )
        conn.execute("DROP TABLE ledger")
        conn.execute("ALTER TABLE ledger__new RENAME TO ledger")
        for statement in (
            "CREATE INDEX IF NOT EXISTS ix_ledger_player ON ledger(merchant_id, player_id, id DESC)",
            "CREATE INDEX IF NOT EXISTS ix_ledger_batch ON ledger(merchant_id, batch_id, id DESC)",
            "CREATE INDEX IF NOT EXISTS ix_ledger_session ON ledger(session_id)",
            "CREATE INDEX IF NOT EXISTS ix_ledger_created ON ledger(merchant_id, created_at DESC, id DESC)",
            "CREATE INDEX IF NOT EXISTS ix_ledger_transfer ON ledger(transfer_group_id)",
            """
            CREATE INDEX IF NOT EXISTS ix_ledger_reason_time
                ON ledger(merchant_id, reason, created_at DESC)
            """,
        ):
            conn.execute(statement)

        conn.execute("DELETE FROM sessions")
        conn.execute("DROP TABLE IF EXISTS sessions")
        conn.execute(
            """
            CREATE TABLE sessions (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                merchant_id   INTEGER NOT NULL REFERENCES merchants(id),
                name          TEXT    NOT NULL DEFAULT '',
                played_at     TEXT    NOT NULL,
                tea_fee_cents INTEGER NOT NULL CHECK (tea_fee_cents >= 0),
                note          TEXT    NOT NULL DEFAULT '',
                operator_id   INTEGER NOT NULL REFERENCES users(id),
                player_count  INTEGER NOT NULL DEFAULT 0,
                created_at    TEXT    NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX ix_sessions_played ON sessions(merchant_id, played_at DESC, id DESC)"
        )
        conn.execute(
            "CREATE INDEX ix_sessions_operator ON sessions(merchant_id, operator_id, played_at)"
        )
        conn.execute("DELETE FROM batches")
        conn.execute("PRAGMA user_version = 8")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v7 → v8 迁移完成：已取消班次，场次改为直接统计")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v8_to_v9(conn: sqlite3.Connection, db_path: Path) -> None:
    """v8 → v9：新增「查战绩」多用户版五张表。

    只建表建索引，不改任何既有表：zj_users 独立于 merchants/users，
    zj_grants.operator_id 仅记录是哪个开发者账号加的次数。
    旧代码不认识这些表，回滚时保留它们即可，不影响记账逻辑。
    """
    backup = _backup(conn, db_path, "pre-v9")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        for statement in ZJ_STATEMENTS:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 9")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v8 → v9 迁移完成：查战绩账号、批次与配额表就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _seed_tool_lists(conn: sqlite3.Connection) -> None:
    """给每个非系统商家预置分类与条目；已存在的分类跳过（幂等）。"""
    stamp = now_text()
    merchants = [
        row[0]
        for row in conn.execute(
            "select id from merchants where is_system = 0 order by id"
        ).fetchall()
    ]
    for merchant_id in merchants:
        for index, (name, items) in enumerate(DEFAULT_TOOL_LISTS):
            exists = conn.execute(
                "select id from tool_lists where merchant_id = ? and name = ?",
                (merchant_id, name),
            ).fetchone()
            if exists:
                continue
            cursor = conn.execute(
                """
                insert into tool_lists (merchant_id, name, sort_order, created_at, updated_at)
                values (?, ?, ?, ?, ?)
                """,
                (merchant_id, name, index, stamp, stamp),
            )
            list_id = int(cursor.lastrowid)
            for order, content in enumerate(items):
                conn.execute(
                    """
                    insert into tool_items
                        (list_id, merchant_id, content, note, sort_order, created_at)
                    values (?, ?, ?, '', ?, ?)
                    """,
                    (list_id, merchant_id, content, order, stamp),
                )


def _upgrade_v9_to_v10(conn: sqlite3.Connection, db_path: Path) -> None:
    """v9 → v10：新增「常用名单」小工具的两张表，并预置分类与条目。"""
    backup = _backup(conn, db_path, "pre-v10")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        for statement in TOOL_STATEMENTS:
            conn.execute(statement)
        _seed_tool_lists(conn)
        conn.execute("PRAGMA user_version = 10")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v9 → v10 迁移完成：常用名单就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v10_to_v11(conn: sqlite3.Connection, db_path: Path) -> None:
    """v10 → v11：玩家增加黑名单标记。只加列，不动历史数据。"""
    backup = _backup(conn, db_path, "pre-v11")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            "ALTER TABLE players ADD COLUMN is_blacklisted INTEGER NOT NULL DEFAULT 0"
            " CHECK (is_blacklisted IN (0, 1))"
        )
        conn.execute("PRAGMA user_version = 11")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v10 → v11 迁移完成：玩家黑名单标记就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v11_to_v12(conn: sqlite3.Connection, db_path: Path) -> None:
    """v11 → v12：玩家赠金、流水现金/赠金拆分与充值活动。

    ledger 需要扩 reason 枚举和新增列，SQLite 不支持直接改 CHECK，因此按原顺序
    重建表并复制全部历史行；旧行的赠金部分统一回填为 0。
    """
    backup = _backup(conn, db_path, "pre-v12")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "players", "bonus_cents"):
            conn.execute(
                "ALTER TABLE players ADD COLUMN bonus_cents INTEGER NOT NULL DEFAULT 0"
                " CHECK (bonus_cents >= 0)"
            )

        if not _column_exists(conn, "ledger", "bonus_amount_cents"):
            new_table = LEDGER_TABLE_STATEMENT.replace(
                "CREATE TABLE IF NOT EXISTS ledger",
                "CREATE TABLE ledger__v12",
                1,
            )
            conn.execute(new_table)
            conn.execute(
                """
                INSERT INTO ledger__v12 (
                    id, merchant_id, player_id, batch_id, session_id, reason,
                    amount_cents, balance_before_cents, balance_after_cents,
                    bonus_amount_cents, deposit_after_cents, bonus_after_cents,
                    counterparty_player_id, transfer_group_id, operator_id,
                    note, created_at
                )
                SELECT id, merchant_id, player_id, batch_id, session_id, reason,
                       amount_cents, balance_before_cents, balance_after_cents,
                       0, balance_after_cents, 0,
                       counterparty_player_id, transfer_group_id, operator_id,
                       note, created_at
                FROM ledger
                """
            )
            conn.execute("DROP TABLE ledger")
            conn.execute("ALTER TABLE ledger__v12 RENAME TO ledger")
            for statement in INDEX_STATEMENTS:
                if " ON ledger" in statement:
                    conn.execute(statement)

        for statement in RECHARGE_CAMPAIGN_STATEMENTS:
            conn.execute(statement)

        conn.execute("PRAGMA user_version = 12")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v11 → v12 迁移完成：玩家赠金与充值活动就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v12_to_v13(conn: sqlite3.Connection, db_path: Path) -> None:
    """v12 → v13：新增撤销加赠金原因 bonus_void 与流水指向列 reverses_ledger_id。

    只加宽 reason 白名单并新增一可空列，全部历史行、ID 与 session_players
    关联原样保留，非破坏性；SQLite 不能改 CHECK，因此重建 ledger 表。
    """
    backup = _backup(conn, db_path, "pre-v13")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "ledger", "reverses_ledger_id"):
            new_table = LEDGER_TABLE_STATEMENT.replace(
                "CREATE TABLE IF NOT EXISTS ledger",
                "CREATE TABLE ledger__v13",
                1,
            )
            conn.execute(new_table)
            conn.execute(
                """
                INSERT INTO ledger__v13 (
                    id, merchant_id, player_id, batch_id, session_id, reason,
                    amount_cents, balance_before_cents, balance_after_cents,
                    bonus_amount_cents, deposit_after_cents, bonus_after_cents,
                    counterparty_player_id, transfer_group_id, operator_id,
                    note, created_at, reverses_ledger_id
                )
                SELECT id, merchant_id, player_id, batch_id, session_id, reason,
                       amount_cents, balance_before_cents, balance_after_cents,
                       bonus_amount_cents, deposit_after_cents, bonus_after_cents,
                       counterparty_player_id, transfer_group_id, operator_id,
                       note, created_at, NULL
                FROM ledger
                """
            )
            conn.execute("DROP TABLE ledger")
            conn.execute("ALTER TABLE ledger__v13 RENAME TO ledger")
            for statement in INDEX_STATEMENTS:
                if " ON ledger" in statement:
                    conn.execute(statement)

        conn.execute("PRAGMA user_version = 13")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v12 → v13 迁移完成：撤销加赠金就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _backfill_settlement_sessions(conn: sqlite3.Connection) -> None:
    """把历史结算已覆盖的场次登记成「已认领」，防止切到场次级幂等后重复发钱。

    只认领结算发生之前创建的场次：v13 之前按区间去重，结算之后补录进同一区间
    的活儿从没付过钱，必须继续留在待结算里。金额一律不回算，以冻结的结算行为准。
    """
    stamp = now_text()
    rows = conn.execute(
        """
        SELECT id, merchant_id, user_id, period_start, period_end, session_count,
               created_at
        FROM dividend_settlements
        WHERE voided_at IS NULL
        ORDER BY id
        """
    ).fetchall()
    predicate = """
        FROM sessions s
        WHERE s.merchant_id = ? AND s.operator_id = ?
          AND substr(s.played_at, 1, 19) >= ?
          AND substr(s.played_at, 1, 19) <= ?
          AND substr(s.created_at, 1, 19) <= ?
          AND NOT EXISTS (
              SELECT 1 FROM dividend_settlement_sessions d
              WHERE d.session_id = s.id AND d.voided_at IS NULL
          )
    """
    for (
        settlement_id,
        merchant_id,
        user_id,
        period_start,
        period_end,
        stored_count,
        settled_at,
    ) in rows:
        start = bound_start_text_safe(period_start)
        end = bound_end_text_safe(period_end)
        if start is None or end is None:
            logger.warning(
                "结算 #%s（商家 %s / 用户 %s）区间无法解析，跳过认领回填：%r ~ %r",
                settlement_id,
                merchant_id,
                user_id,
                period_start,
                period_end,
            )
            continue
        args = (
            merchant_id,
            user_id,
            start[:19],
            end[:19],
            (settled_at or "")[:19],
        )
        matched = conn.execute(f"SELECT COUNT(*) {predicate}", args).fetchone()[0]
        conn.execute(
            f"""
            INSERT OR IGNORE INTO dividend_settlement_sessions (
                settlement_id, session_id, user_id, merchant_id, tea_cents, created_at
            )
            SELECT ?, s.id, s.operator_id, s.merchant_id,
                   s.tea_fee_cents * s.player_count, ?
            {predicate}
            """,
            (settlement_id, stamp, *args),
        )
        if matched:
            logger.info(
                "结算 #%s 回填认领 %s 场（存量记录 %s 场）",
                settlement_id,
                matched,
                stored_count,
            )
        if matched != int(stored_count or 0):
            logger.warning(
                "结算 #%s 回填场数 %s 与存量 session_count %s 不一致，"
                "请人工核对该区间是否需要补发",
                settlement_id,
                matched,
                stored_count,
            )


def _upgrade_v13_to_v14(conn: sqlite3.Connection, db_path: Path) -> None:
    """v13 → v14：分红幂等从「区间去重」改为「按场次认领」，并支持冲销式撤销。

    只新增一张认领表和三个可空列，历史结算的金额与区间一字不动，非破坏性。
    """
    backup = _backup(conn, db_path, "pre-v14")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "dividend_settlements", "voided_at"):
            conn.execute(
                "ALTER TABLE dividend_settlements ADD COLUMN voided_at TEXT"
            )
        if not _column_exists(conn, "dividend_settlements", "voided_by"):
            conn.execute(
                "ALTER TABLE dividend_settlements ADD COLUMN voided_by INTEGER"
            )
        if not _column_exists(conn, "dividend_settlements", "void_note"):
            conn.execute(
                "ALTER TABLE dividend_settlements "
                "ADD COLUMN void_note TEXT NOT NULL DEFAULT ''"
            )
        conn.execute(DIVIDEND_SETTLEMENT_SESSION_TABLE)
        for statement in DIVIDEND_CLAIM_INDEX_STATEMENTS:
            conn.execute(statement)
        _backfill_settlement_sessions(conn)
        conn.execute("PRAGMA user_version = 14")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v13 → v14 迁移完成：分红按场次认领，支持冲销")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v14_to_v15(conn: sqlite3.Connection, db_path: Path) -> None:
    """v14 → v15：发工资。

    users 加可空列 salary_player_id（绑定的工资账户），新增 salary_payments 记录表，
    并加「每人每工资日只一条未冲销」的唯一索引防重复发。仅加列 / 加表 / 加索引，非破坏。
    """
    backup = _backup(conn, db_path, "pre-v15")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "users", "salary_player_id"):
            conn.execute(
                "ALTER TABLE users ADD COLUMN salary_player_id INTEGER REFERENCES players(id)"
            )
        conn.execute(SALARY_PAYMENT_TABLE)
        for statement in SALARY_INDEX_STATEMENTS:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 15")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v14 → v15 迁移完成：发工资账户绑定与发放记录")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v15_to_v16(conn: sqlite3.Connection, db_path: Path) -> None:
    """v15 → v16：撤回一局改为红冲退费流水 + 软撤回场次。

    1) sessions 加可空列 voided_at / voided_by / void_note；
    2) 重建 ledger 表放宽 CHECK 约束加入 session_void（完整保留所有历史行、ID 与外键）。
    纯增量非破坏性迁移。
    """
    backup = _backup(conn, db_path, "pre-v16")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "sessions", "voided_at"):
            conn.execute("ALTER TABLE sessions ADD COLUMN voided_at TEXT")
        if not _column_exists(conn, "sessions", "voided_by"):
            conn.execute(
                "ALTER TABLE sessions ADD COLUMN voided_by INTEGER REFERENCES users(id)"
            )
        if not _column_exists(conn, "sessions", "void_note"):
            conn.execute(
                "ALTER TABLE sessions ADD COLUMN void_note TEXT NOT NULL DEFAULT ''"
            )

        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='ledger'"
        ).fetchone()
        ledger_sql = row[0] if row and row[0] else ""
        if "session_void" not in ledger_sql:
            new_table = LEDGER_TABLE_STATEMENT.replace(
                "CREATE TABLE IF NOT EXISTS ledger",
                "CREATE TABLE ledger__v16",
                1,
            )
            conn.execute(new_table)
            conn.execute(
                """
                INSERT INTO ledger__v16 (
                    id, merchant_id, player_id, batch_id, session_id, reason,
                    amount_cents, balance_before_cents, balance_after_cents,
                    bonus_amount_cents, deposit_after_cents, bonus_after_cents,
                    counterparty_player_id, transfer_group_id, operator_id,
                    note, created_at, reverses_ledger_id
                )
                SELECT id, merchant_id, player_id, batch_id, session_id, reason,
                       amount_cents, balance_before_cents, balance_after_cents,
                       bonus_amount_cents, deposit_after_cents, bonus_after_cents,
                       counterparty_player_id, transfer_group_id, operator_id,
                       note, created_at, reverses_ledger_id
                FROM ledger
                """
            )
            conn.execute("DROP TABLE ledger")
            conn.execute("ALTER TABLE ledger__v16 RENAME TO ledger")
            for statement in INDEX_STATEMENTS:
                if " ON ledger" in statement:
                    conn.execute(statement)

        conn.execute("PRAGMA user_version = 16")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v15 → v16 迁移完成：场次软撤回与红冲退茶水流水就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v16_to_v17(conn: sqlite3.Connection, db_path: Path) -> None:
    """v17：users 增加 can_edit_ledger_operator 定向权限列（仅加列、非破坏）。"""
    _backup(conn, db_path, "pre-v17")
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        cols = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "can_edit_ledger_operator" not in cols:
            conn.execute(
                "ALTER TABLE users ADD COLUMN can_edit_ledger_operator "
                "INTEGER NOT NULL DEFAULT 0 CHECK (can_edit_ledger_operator IN (0, 1))"
            )
        conn.execute("PRAGMA user_version = 17")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v16 → v17 迁移完成：账号定向改流水操作人权限列就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v17_to_v18(conn: sqlite3.Connection, db_path: Path) -> None:
    """v18：ledger 增加可空列 summary_operator_id，拆分流水显示操作人与看板汇总归属（仅加列、非破坏）。"""
    _backup(conn, db_path, "pre-v18")
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        cols = {row[1] for row in conn.execute("PRAGMA table_info(ledger)").fetchall()}
        if "summary_operator_id" not in cols:
            conn.execute(
                "ALTER TABLE ledger ADD COLUMN summary_operator_id INTEGER REFERENCES users(id)"
            )
        conn.execute("PRAGMA user_version = 18")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v17 → v18 迁移完成：流水看板汇总归属列就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _seed_jiguang_roster(conn: sqlite3.Connection) -> None:
    """v19：仅对「极光电竞」预置极光杯 S2 的 54 条初始报名名单，其他商家不预置。"""
    row = conn.execute(
        "SELECT id FROM merchants WHERE name = ? AND is_system = 0",
        (JIGUANG_MERCHANT_NAME,),
    ).fetchone()
    if row is None:
        return
    merchant_id = int(row[0])
    stamp = now_text()
    conn.execute(
        "INSERT OR IGNORE INTO roster_configs (merchant_id, title, extra_columns, updated_at) "
        "VALUES (?, ?, '[]', ?)",
        (merchant_id, JIGUANG_ROSTER_TITLE, stamp),
    )
    has_entries = conn.execute(
        "SELECT 1 FROM roster_entries WHERE merchant_id = ? LIMIT 1",
        (merchant_id,),
    ).fetchone()
    if has_entries is not None:
        return
    conn.executemany(
        "INSERT INTO roster_entries "
        "(merchant_id, sort_order, game_id, rank_text, role_text, extra_values, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, '{}', ?, ?)",
        [
            (merchant_id, idx, game_id, rank_text, role_text, stamp, stamp)
            for idx, (game_id, rank_text, role_text) in enumerate(
                JIGUANG_S2_ROSTER_ENTRIES
            )
        ],
    )


def _upgrade_v18_to_v19(conn: sqlite3.Connection, db_path: Path) -> None:
    """v19：新增小工具「报名名单」（roster_configs + roster_entries），仅新增表，非破坏。"""
    _backup(conn, db_path, "pre-v19")
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        for statement in ROSTER_STATEMENTS:
            conn.execute(statement)
        _seed_jiguang_roster(conn)
        conn.execute("PRAGMA user_version = 19")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v18 → v19 迁移完成：小工具报名名单表就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v19_to_v20(conn: sqlite3.Connection, db_path: Path) -> None:
    """v20：users 增加可空列 dividend_rate_percent，支持按账号配置分红比例（仅加列、非破坏）。"""
    _backup(conn, db_path, "pre-v20")
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        cols = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "dividend_rate_percent" not in cols:
            conn.execute(
                "ALTER TABLE users ADD COLUMN dividend_rate_percent INTEGER "
                "CHECK (dividend_rate_percent IS NULL OR (dividend_rate_percent >= 0 AND dividend_rate_percent <= 100))"
            )
        conn.execute("PRAGMA user_version = 20")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v19 → v20 迁移完成：账号分红比例列就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v20_to_v21(conn: sqlite3.Connection, db_path: Path) -> None:
    """v21：players 增加可空列 custom_tea_cents（玩家专属茶水，仅加列、非破坏）。"""
    _backup(conn, db_path, "pre-v21")
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        cols = {row[1] for row in conn.execute("PRAGMA table_info(players)").fetchall()}
        if "custom_tea_cents" not in cols:
            conn.execute(
                "ALTER TABLE players ADD COLUMN custom_tea_cents INTEGER "
                "CHECK (custom_tea_cents IS NULL OR custom_tea_cents >= 0)"
            )
        conn.execute("PRAGMA user_version = 21")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v20 → v21 迁移完成：玩家专属茶水列就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v21_to_v22(conn: sqlite3.Connection, db_path: Path) -> None:
    """v22：新增频道收支三张表（配置、明细、凭证），仅加表/加索引，非破坏，不回填历史工资。"""
    _backup(conn, db_path, "pre-v22")
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        for statement in CHANNEL_FINANCE_STATEMENTS:
            conn.execute(statement)
        if not _column_exists(conn, "channel_finance_configs", "expense_presets"):
            conn.execute(
                "ALTER TABLE channel_finance_configs ADD COLUMN expense_presets TEXT NOT NULL DEFAULT ''"
            )
        conn.execute("PRAGMA user_version = 22")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v21 → v22 迁移完成：频道收支表就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v22_to_v23(conn: sqlite3.Connection, db_path: Path) -> None:
    """v23：users 增加 can_pay_salary 发工资定向权限列（存量门店管理员默认回填为 1，新建默认 0）。"""
    _backup(conn, db_path, "pre-v23")
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        if not _column_exists(conn, "users", "can_pay_salary"):
            conn.execute(
                "ALTER TABLE users ADD COLUMN can_pay_salary "
                "INTEGER NOT NULL DEFAULT 0 CHECK (can_pay_salary IN (0, 1))"
            )
            conn.execute(
                "UPDATE users SET can_pay_salary = 1 "
                "WHERE role = 'admin' AND is_superadmin = 0"
            )
        conn.execute("PRAGMA user_version = 23")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v22 → v23 迁移完成：发工资定向权限列就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v23_to_v24(conn: sqlite3.Connection, db_path: Path) -> None:
    """v23 → v24：引入玩家端（专属查询凭据列 + 玩家评论墙与点赞表）。仅加列/加表、非破坏。"""
    backup = _backup(conn, db_path, "pre-v24")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        player_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(players)").fetchall()
        }
        if "portal_token" not in player_cols:
            conn.execute("ALTER TABLE players ADD COLUMN portal_token TEXT")
        if "portal_code" not in player_cols:
            conn.execute("ALTER TABLE players ADD COLUMN portal_code TEXT")
        for statement in PLAYER_PORTAL_STATEMENTS:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 24")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v23 → v24 迁移完成：玩家端查询凭据与评论墙表就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v24_to_v25(conn: sqlite3.Connection, db_path: Path) -> None:
    """v24 → v25：引入频道签到活动配置表与发奖记录表。仅加表、非破坏。"""
    backup = _backup(conn, db_path, "pre-v25")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        for statement in CHECKIN_STATEMENTS:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 25")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v24 → v25 迁移完成：频道签到配置与发奖记录表就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v25_to_v26(conn: sqlite3.Connection, db_path: Path) -> None:
    """v25 → v26：players 新增签到报名标记与报名日期列。仅加列、非破坏。"""
    backup = _backup(conn, db_path, "pre-v26")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(players)").fetchall()}
        if "checkin_enrolled" not in cols:
            conn.execute(
                "ALTER TABLE players ADD COLUMN checkin_enrolled INTEGER NOT NULL DEFAULT 0 "
                "CHECK (checkin_enrolled IN (0, 1))"
            )
        if "checkin_enrolled_on" not in cols:
            conn.execute("ALTER TABLE players ADD COLUMN checkin_enrolled_on TEXT")
        conn.execute("PRAGMA user_version = 26")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v25 → v26 迁移完成：玩家签到报名标记列就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v26_to_v27(conn: sqlite3.Connection, db_path: Path) -> None:
    """v26 → v27：引入记账清包模式（sessions/session_players 扩展、ledger 扩展、workbench_tables）。仅增量加表/加列/放宽约束，非破坏。"""
    backup = _backup(conn, db_path, "pre-v27")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        session_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(sessions)").fetchall()
        }
        if "mode" not in session_cols:
            conn.execute(
                "ALTER TABLE sessions ADD COLUMN mode TEXT NOT NULL DEFAULT 'normal' "
                "CHECK (mode IN ('normal', 'settle'))"
            )
        if "settle_stake_cents" not in session_cols:
            conn.execute(
                "ALTER TABLE sessions ADD COLUMN settle_stake_cents INTEGER NOT NULL DEFAULT 0 "
                "CHECK (settle_stake_cents >= 0)"
            )

        sp_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(session_players)").fetchall()
        }
        if "side" not in sp_cols:
            conn.execute(
                "ALTER TABLE session_players ADD COLUMN side TEXT NOT NULL DEFAULT '' "
                "CHECK (side IN ('', 'win', 'loss'))"
            )
        if "settle_cents" not in sp_cols:
            conn.execute(
                "ALTER TABLE session_players ADD COLUMN settle_cents INTEGER NOT NULL DEFAULT 0"
            )
        if "settle_ledger_id" not in sp_cols:
            conn.execute(
                "ALTER TABLE session_players ADD COLUMN settle_ledger_id INTEGER REFERENCES ledger(id)"
            )

        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='ledger'"
        ).fetchone()
        ledger_sql = row[0] if row and row[0] else ""
        if "settle_win" not in ledger_sql:
            new_table = LEDGER_TABLE_STATEMENT.replace(
                "CREATE TABLE IF NOT EXISTS ledger",
                "CREATE TABLE ledger__v27",
                1,
            )
            conn.execute(new_table)
            conn.execute(
                """
                INSERT INTO ledger__v27 (
                    id, merchant_id, player_id, batch_id, session_id, reason,
                    amount_cents, balance_before_cents, balance_after_cents,
                    bonus_amount_cents, deposit_after_cents, bonus_after_cents,
                    reverses_ledger_id, counterparty_player_id, transfer_group_id,
                    operator_id, summary_operator_id, note, created_at
                )
                SELECT id, merchant_id, player_id, batch_id, session_id, reason,
                       amount_cents, balance_before_cents, balance_after_cents,
                       bonus_amount_cents, deposit_after_cents, bonus_after_cents,
                       reverses_ledger_id, counterparty_player_id, transfer_group_id,
                       operator_id, summary_operator_id, note, created_at
                FROM ledger
                """
            )
            conn.execute("DROP TABLE ledger")
            conn.execute("ALTER TABLE ledger__v27 RENAME TO ledger")
            for statement in INDEX_STATEMENTS:
                if " ON ledger" in statement:
                    conn.execute(statement)

        for statement in WORKBENCH_STATEMENTS:
            conn.execute(statement)

        conn.execute("PRAGMA user_version = 27")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v26 → v27 迁移完成：记账清包模式与工作台桌卡表就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v27_to_v28(conn: sqlite3.Connection, db_path: Path) -> None:
    """v27 → v28：记录玩家段位位置（account）的最后维护人与维护时间，并按审计/创建人回填存量数据。"""
    backup = _backup(conn, db_path, "pre-v28")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        player_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(players)").fetchall()
        }
        if "account_updated_by" not in player_cols:
            conn.execute(
                "ALTER TABLE players ADD COLUMN account_updated_by INTEGER REFERENCES users(id)"
            )
        if "account_updated_at" not in player_cols:
            conn.execute(
                "ALTER TABLE players ADD COLUMN account_updated_at TEXT"
            )

        # 对历史已填段位位置的玩家回填最近一次创建/修改该玩家的店员或管理员；无审计记录则回退为创建人
        rows = conn.execute(
            """
            SELECT p.id, p.merchant_id, p.creator_id, p.created_at
            FROM players p
            WHERE p.deleted_at IS NULL
              AND TRIM(COALESCE(p.account, '')) != ''
              AND p.account_updated_by IS NULL
            """
        ).fetchall()
        for pid, mid, creator_id, created_at in rows:
            audit_row = conn.execute(
                """
                SELECT a.user_id, a.created_at
                FROM audit_logs a
                JOIN users u ON u.id = a.user_id
                WHERE a.merchant_id = ?
                  AND a.target_type = 'player'
                  AND CAST(a.target_id AS INTEGER) = ?
                  AND a.action IN ('update_player', 'create_player')
                ORDER BY a.id DESC
                LIMIT 1
                """,
                (mid, pid),
            ).fetchone()
            maintainer_id = audit_row[0] if audit_row else creator_id
            maintained_at = audit_row[1] if audit_row else created_at
            conn.execute(
                "UPDATE players SET account_updated_by = ?, account_updated_at = ? WHERE id = ?",
                (maintainer_id, maintained_at, pid),
            )

        conn.execute("PRAGMA user_version = 28")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v27 → v28 迁移完成：players.account_updated_by / account_updated_at 已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v28_to_v29(conn: sqlite3.Connection, db_path: Path) -> None:
    """v28 → v29：sessions 增加战绩图留存路径与 MIME 列，仅加列、非破坏。"""
    backup = _backup(conn, db_path, "pre-v29")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(sessions)").fetchall()}
        if "match_image_path" not in cols:
            conn.execute("ALTER TABLE sessions ADD COLUMN match_image_path TEXT")
        if "match_image_mime" not in cols:
            conn.execute("ALTER TABLE sessions ADD COLUMN match_image_mime TEXT")

        conn.execute("PRAGMA user_version = 29")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v28 → v29 迁移完成：sessions.match_image_path / match_image_mime 已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v29_to_v30(conn: sqlite3.Connection, db_path: Path) -> None:
    """v29 → v30：为「极光电竞」预置默认官网地址 https://jg.mwdec25.cn/，其余商家默认留空。"""
    backup = _backup(conn, db_path, "pre-v30")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            "SELECT id FROM merchants WHERE name = ? AND is_system = 0 LIMIT 1",
            (JIGUANG_MERCHANT_NAME,),
        ).fetchone()
        if row is not None:
            stamp = now_text()
            conn.execute(
                "INSERT OR IGNORE INTO merchant_settings (merchant_id, key, value, updated_at, updated_by)"
                " VALUES (?, 'website_url', 'https://jg.mwdec25.cn/', ?, NULL)",
                (int(row[0]), stamp),
            )

        conn.execute("PRAGMA user_version = 30")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v29 → v30 迁移完成：已就绪门店官网配置项")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v30_to_v31(conn: sqlite3.Connection, db_path: Path) -> None:
    """v30 → v31：users 增加 hide_in_dashboard，支持在看板「时段操作人汇总」隐藏指定账号，并为发工资专用号默认开启。"""
    backup = _backup(conn, db_path, "pre-v31")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "users", "hide_in_dashboard"):
            conn.execute(
                "ALTER TABLE users ADD COLUMN hide_in_dashboard "
                "INTEGER NOT NULL DEFAULT 0 CHECK (hide_in_dashboard IN (0, 1))"
            )
            conn.execute(
                """
                UPDATE users
                SET hide_in_dashboard = 1
                WHERE is_superadmin = 0
                  AND (LOWER(TRIM(username)) = 'gongzi' OR TRIM(display_name) = '发工资')
                """
            )

        conn.execute("PRAGMA user_version = 31")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v30 → v31 迁移完成：users.hide_in_dashboard 已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v31_to_v32(conn: sqlite3.Connection, db_path: Path) -> None:
    """v31 → v32：sessions 增加 skip_tea（纯清包不扣茶水/不计局数标记），仅加列、非破坏。"""
    backup = _backup(conn, db_path, "pre-v32")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "sessions", "skip_tea"):
            conn.execute(
                "ALTER TABLE sessions ADD COLUMN skip_tea "
                "INTEGER NOT NULL DEFAULT 0 CHECK (skip_tea IN (0, 1))"
            )

        conn.execute("PRAGMA user_version = 32")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v31 → v32 迁移完成：sessions.skip_tea 已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v32_to_v33(conn: sqlite3.Connection, db_path: Path) -> None:
    """v32 → v33：发工资支持按店员选择微信转账（持久化记忆、不入押金、同批记账与撤销）。

    1) users 增加 salary_pay_method（'deposit' | 'wechat'，默认 'deposit'）；
    2) 重建 salary_payments（无损保留全部历史行与 ID）：player_id 改为可空，
       新增 pay_method（默认 'deposit'）与 paid_by（自动从历史 ledger.operator_id 回填）。
    """
    backup = _backup(conn, db_path, "pre-v33")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "users", "salary_pay_method"):
            conn.execute(
                "ALTER TABLE users ADD COLUMN salary_pay_method "
                "TEXT NOT NULL DEFAULT 'deposit' "
                "CHECK (salary_pay_method IN ('deposit', 'wechat'))"
            )

        if _table_exists(conn, "salary_payments"):
            cols_info = conn.execute("PRAGMA table_info(salary_payments)").fetchall()
            col_map = {row[1]: row for row in cols_info}
            has_pay_method = "pay_method" in col_map
            has_paid_by = "paid_by" in col_map
            player_id_notnull = bool(col_map.get("player_id") and col_map["player_id"][3])

            if (not has_pay_method) or (not has_paid_by) or player_id_notnull:
                conn.execute("ALTER TABLE salary_payments RENAME TO salary_payments_old")
                conn.execute(SALARY_PAYMENT_TABLE)
                pay_method_expr = "pay_method" if has_pay_method else "'deposit'"
                paid_by_expr = (
                    "COALESCE(paid_by, (SELECT l.operator_id FROM ledger l WHERE l.id = salary_payments_old.ledger_entry_id))"
                    if has_paid_by
                    else "(SELECT l.operator_id FROM ledger l WHERE l.id = salary_payments_old.ledger_entry_id)"
                )
                conn.execute(
                    f"""
                    INSERT INTO salary_payments (
                        id, merchant_id, user_id, player_id, pay_method,
                        amount_cents, wage_date, period_start, period_end,
                        batch_id, ledger_entry_id, paid_by, note,
                        voided_at, voided_by, created_at
                    )
                    SELECT
                        id, merchant_id, user_id, player_id, {pay_method_expr},
                        amount_cents, wage_date, period_start, period_end,
                        batch_id, ledger_entry_id, {paid_by_expr}, note,
                        voided_at, voided_by, created_at
                    FROM salary_payments_old
                    """
                )
                conn.execute("DROP TABLE salary_payments_old")
                for statement in SALARY_INDEX_STATEMENTS:
                    conn.execute(statement)
            else:
                conn.execute(
                    """
                    UPDATE salary_payments
                    SET paid_by = (
                        SELECT l.operator_id FROM ledger l
                        WHERE l.id = salary_payments.ledger_entry_id
                    )
                    WHERE paid_by IS NULL AND ledger_entry_id IS NOT NULL
                    """
                )
        else:
            conn.execute(SALARY_PAYMENT_TABLE)
            for statement in SALARY_INDEX_STATEMENTS:
                conn.execute(statement)

        conn.execute("PRAGMA user_version = 33")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v32 → v33 迁移完成：发工资微信转账字段已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v33_to_v34(conn: sqlite3.Connection, db_path: Path) -> None:
    """v33 → v34：users 新增 salary_quick_token 快捷发薪密钥列；未绑定押金账户的存量账号默认切换为微信转账。"""
    backup = _backup(conn, db_path, "pre-v34")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "users", "salary_quick_token"):
            conn.execute("ALTER TABLE users ADD COLUMN salary_quick_token TEXT")
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS ux_users_salary_quick_token
                ON users(salary_quick_token) WHERE salary_quick_token IS NOT NULL
            """
        )
        if _column_exists(conn, "users", "salary_pay_method") and _column_exists(
            conn, "users", "salary_player_id"
        ):
            conn.execute(
                """
                UPDATE users
                SET salary_pay_method = 'wechat'
                WHERE salary_player_id IS NULL
                  AND salary_pay_method = 'deposit'
                """
            )
        conn.execute("PRAGMA user_version = 34")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v33 → v34 迁移完成：默认微信转账与快捷发薪令牌已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v34_to_v35(conn: sqlite3.Connection, db_path: Path) -> None:
    """v34 → v35：默认发薪方式改回押金账户（deposit），将未绑定押金账户的账号回调为 'deposit'。"""
    backup = _backup(conn, db_path, "pre-v35")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if _column_exists(conn, "users", "salary_pay_method") and _column_exists(
            conn, "users", "salary_player_id"
        ):
            conn.execute(
                """
                UPDATE users
                SET salary_pay_method = 'deposit'
                WHERE salary_player_id IS NULL
                  AND salary_pay_method = 'wechat'
                """
            )
        conn.execute("PRAGMA user_version = 35")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v34 → v35 迁移完成：默认发薪方式已回调为 deposit")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v35_to_v36(conn: sqlite3.Connection, db_path: Path) -> None:
    """v35 → v36：roster_entries 增加 created_by / updated_by 并从历史 audit_logs 回填。"""
    backup = _backup(conn, db_path, "pre-v36")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if _table_exists(conn, "roster_entries"):
            if not _column_exists(conn, "roster_entries", "created_by"):
                conn.execute(
                    "ALTER TABLE roster_entries ADD COLUMN created_by INTEGER REFERENCES users(id)"
                )
            if not _column_exists(conn, "roster_entries", "updated_by"):
                conn.execute(
                    "ALTER TABLE roster_entries ADD COLUMN updated_by INTEGER REFERENCES users(id)"
                )
            if _table_exists(conn, "audit_logs"):
                conn.execute(
                    """
                    UPDATE roster_entries
                    SET created_by = (
                        SELECT a.user_id
                        FROM audit_logs a
                        WHERE a.merchant_id = roster_entries.merchant_id
                          AND a.action = 'roster_entry_create'
                          AND a.target_type = 'roster_entry'
                          AND a.target_id = CAST(roster_entries.id AS TEXT)
                          AND a.user_id IS NOT NULL
                          AND EXISTS (SELECT 1 FROM users u WHERE u.id = a.user_id)
                        ORDER BY a.id ASC
                        LIMIT 1
                    )
                    WHERE created_by IS NULL
                    """
                )
                conn.execute(
                    """
                    UPDATE roster_entries
                    SET updated_by = COALESCE(
                        (
                            SELECT a.user_id
                            FROM audit_logs a
                            WHERE a.merchant_id = roster_entries.merchant_id
                              AND a.action = 'roster_entry_update'
                              AND a.target_type = 'roster_entry'
                              AND a.target_id = CAST(roster_entries.id AS TEXT)
                              AND a.user_id IS NOT NULL
                              AND EXISTS (SELECT 1 FROM users u WHERE u.id = a.user_id)
                            ORDER BY a.id DESC
                            LIMIT 1
                        ),
                        created_by
                    )
                    WHERE updated_by IS NULL
                    """
                )
        conn.execute("PRAGMA user_version = 36")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v35 → v36 迁移完成：roster_entries 操作人字段已就绪并回填")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v36_to_v37(conn: sqlite3.Connection, db_path: Path) -> None:
    """v36 → v37：sessions 增加可空列 external_game_id 及部分索引（战绩查询清包防重标记），非破坏。"""
    backup = _backup(conn, db_path, "pre-v37")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "sessions", "external_game_id"):
            conn.execute("ALTER TABLE sessions ADD COLUMN external_game_id TEXT")
        for statement in SESSION_EXTERNAL_GAME_INDEX_STATEMENTS:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 37")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v36 → v37 迁移完成：sessions.external_game_id 已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v37_to_v38(conn: sqlite3.Connection, db_path: Path) -> None:
    """v37 → v38：新增按账号独立的玩家自定义分组表（player_groups / player_group_members），非破坏。"""
    backup = _backup(conn, db_path, "pre-v38")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        for statement in PLAYER_GROUP_STATEMENTS + PLAYER_GROUP_INDEX_STATEMENTS:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 38")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v37 → v38 迁移完成：player_groups / player_group_members 已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v38_to_v39(conn: sqlite3.Connection, db_path: Path) -> None:
    """v38 → v39：players 新增可空列 purged_at（回收站彻底移出标记），非破坏。"""
    backup = _backup(conn, db_path, "pre-v39")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "players", "purged_at"):
            conn.execute("ALTER TABLE players ADD COLUMN purged_at TEXT")
        conn.execute("PRAGMA user_version = 39")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v38 → v39 迁移完成：players.purged_at 已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v39_to_v40(conn: sqlite3.Connection, db_path: Path) -> None:
    """v39 → v40：新增荣誉榜配置表 honor_configs，非破坏。"""
    backup = _backup(conn, db_path, "pre-v40")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        for statement in HONOR_STATEMENTS:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 40")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v39 → v40 迁移完成：honor_configs 已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v40_to_v41(conn: sqlite3.Connection, db_path: Path) -> None:
    """v40 → v41：users 新增可空列 deleted_at（已停用账号归档隐藏），非破坏。"""
    backup = _backup(conn, db_path, "pre-v41")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "users", "deleted_at"):
            conn.execute("ALTER TABLE users ADD COLUMN deleted_at TEXT")
        conn.execute("PRAGMA user_version = 41")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v40 → v41 迁移完成：users.deleted_at 已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v41_to_v42(conn: sqlite3.Connection, db_path: Path) -> None:
    """v41 → v42：players 新增荣誉宣言列，新增 honor_reactions 表，非破坏。"""
    backup = _backup(conn, db_path, "pre-v42")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "players", "honor_motto"):
            conn.execute(
                "ALTER TABLE players ADD COLUMN honor_motto TEXT NOT NULL DEFAULT ''"
            )
        if not _column_exists(conn, "players", "honor_motto_updated_at"):
            conn.execute(
                "ALTER TABLE players ADD COLUMN honor_motto_updated_at TEXT"
            )
        for statement in HONOR_COMMUNITY_STATEMENTS:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 42")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v41 → v42 迁移完成：honor_motto 与 honor_reactions 已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v42_to_v43(conn: sqlite3.Connection, db_path: Path) -> None:
    """v42 → v43：新增 checkin_manual_days 表（频道签到管理员手动打卡），非破坏。"""
    backup = _backup(conn, db_path, "pre-v43")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        for statement in CHECKIN_MANUAL_STATEMENTS:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 43")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v42 → v43 迁移完成：checkin_manual_days 已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v43_to_v44(conn: sqlite3.Connection, db_path: Path) -> None:
    """v43 → v44：支持多商家同名账号（merchants.login_code + 按商家局部唯一用户名索引），非破坏。"""
    backup = _backup(conn, db_path, "pre-v44")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "merchants", "login_code"):
            conn.execute("ALTER TABLE merchants ADD COLUMN login_code TEXT")
        _backfill_merchant_login_codes(conn)
        conn.execute("DROP INDEX IF EXISTS ux_users_username")
        for statement in MERCHANT_LOGIN_CODE_INDEX_STATEMENTS:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 44")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v43 → v44 迁移完成：merchants.login_code 与按商家用户名唯一索引已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v44_to_v45(conn: sqlite3.Connection, db_path: Path) -> None:
    """v44 → v45：merchants 新增 deleted_at，释放已归档删除商家的名称与门店编码，非破坏。"""
    backup = _backup(conn, db_path, "pre-v45")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "merchants", "deleted_at"):
            conn.execute("ALTER TABLE merchants ADD COLUMN deleted_at TEXT")
        conn.execute("DROP INDEX IF EXISTS ux_merchants_name")
        conn.execute("DROP INDEX IF EXISTS ux_merchants_login_code")
        for statement in MERCHANT_DELETED_AT_INDEX_STATEMENTS:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 45")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v44 → v45 迁移完成：merchants.deleted_at 与局部唯一索引已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v45_to_v46(conn: sqlite3.Connection, db_path: Path) -> None:
    """v45 → v46：新增 lottery_configs / lottery_prizes / lottery_draws 表，非破坏。"""
    backup = _backup(conn, db_path, "pre-v46")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        for statement in LOTTERY_STATEMENTS:
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 46")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v45 → v46 迁移完成：幸运抽奖表结构已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v46_to_v47(conn: sqlite3.Connection, db_path: Path) -> None:
    """v46 → v47：幸运抽奖改为打几局抽几局，新增 max_draws_per_day 与 draw_seq，保留全部历史行与 ID。"""
    backup = _backup(conn, db_path, "pre-v47")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if not _column_exists(conn, "lottery_configs", "max_draws_per_day"):
            conn.execute(
                "ALTER TABLE lottery_configs ADD COLUMN max_draws_per_day INTEGER"
                " CHECK (max_draws_per_day IS NULL OR max_draws_per_day >= 1)"
            )
        if not _column_exists(conn, "lottery_draws", "draw_seq"):
            conn.execute("ALTER TABLE lottery_draws RENAME TO lottery_draws_v46")
            conn.execute(
                """
                CREATE TABLE lottery_draws (
                    id               INTEGER PRIMARY KEY AUTOINCREMENT,
                    merchant_id      INTEGER NOT NULL REFERENCES merchants(id),
                    player_id        INTEGER NOT NULL REFERENCES players(id),
                    lottery_day      TEXT    NOT NULL,
                    draw_seq         INTEGER NOT NULL DEFAULT 1 CHECK (draw_seq >= 1),
                    games_count      INTEGER NOT NULL DEFAULT 0 CHECK (games_count >= 0),
                    prize_id         INTEGER REFERENCES lottery_prizes(id),
                    slot_index       INTEGER NOT NULL CHECK (slot_index >= 0 AND slot_index <= 7),
                    prize_name       TEXT    NOT NULL,
                    prize_type       TEXT    NOT NULL CHECK (prize_type IN ('empty', 'deposit', 'custom')),
                    amount_cents     INTEGER NOT NULL DEFAULT 0 CHECK (amount_cents >= 0),
                    cost_cents       INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
                    status           TEXT    NOT NULL DEFAULT 'fulfilled'
                                     CHECK (status IN ('fulfilled', 'pending', 'redeemed')),
                    ledger_entry_id  INTEGER REFERENCES ledger(id),
                    channel_entry_id INTEGER REFERENCES channel_finance_entries(id),
                    operator_id      INTEGER REFERENCES users(id),
                    redeemed_at      TEXT,
                    redeemed_by      INTEGER REFERENCES users(id),
                    redeem_note      TEXT    NOT NULL DEFAULT '',
                    created_at       TEXT    NOT NULL,
                    UNIQUE (merchant_id, player_id, lottery_day, draw_seq)
                )
                """
            )
            conn.execute(
                """
                INSERT INTO lottery_draws (
                    id, merchant_id, player_id, lottery_day, draw_seq, games_count,
                    prize_id, slot_index, prize_name, prize_type, amount_cents, cost_cents,
                    status, ledger_entry_id, channel_entry_id, operator_id,
                    redeemed_at, redeemed_by, redeem_note, created_at
                )
                SELECT
                    id, merchant_id, player_id, lottery_day, 1, games_count,
                    prize_id, slot_index, prize_name, prize_type, amount_cents, cost_cents,
                    status, ledger_entry_id, channel_entry_id, operator_id,
                    redeemed_at, redeemed_by, redeem_note, created_at
                FROM lottery_draws_v46
                """
            )
            conn.execute("DROP TABLE lottery_draws_v46")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS ix_lottery_draws_merchant_time ON lottery_draws(merchant_id, id DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS ix_lottery_draws_merchant_day_prize ON lottery_draws(merchant_id, lottery_day, prize_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS ix_lottery_draws_ledger ON lottery_draws(merchant_id, ledger_entry_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS ix_lottery_draws_merchant_status ON lottery_draws(merchant_id, status, id DESC)"
            )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS ix_lottery_draws_merchant_player_day ON lottery_draws(merchant_id, player_id, lottery_day)"
        )
        conn.execute("PRAGMA user_version = 47")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v46 → v47 迁移完成：幸运抽奖已支持打几局抽几局与每日次数上限")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _upgrade_v47_to_v48(conn: sqlite3.Connection, db_path: Path) -> None:
    """v47 → v48：新增 lottery_grants 表，lottery_draws 新增 source 与 grant_id 列，纯增量非破坏。"""
    backup = _backup(conn, db_path, "pre-v48")
    logger.info("迁移前已备份：%s", backup)

    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS lottery_grants (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                merchant_id INTEGER NOT NULL REFERENCES merchants(id),
                player_id   INTEGER NOT NULL REFERENCES players(id),
                count       INTEGER NOT NULL CHECK (count >= 1),
                used_count  INTEGER NOT NULL DEFAULT 0 CHECK (used_count >= 0 AND used_count <= count),
                note        TEXT    NOT NULL DEFAULT '',
                operator_id INTEGER NOT NULL REFERENCES users(id),
                created_at  TEXT    NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS ix_lottery_grants_merchant_time ON lottery_grants(merchant_id, id DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS ix_lottery_grants_merchant_player ON lottery_grants(merchant_id, player_id, id ASC)"
        )
        if not _column_exists(conn, "lottery_draws", "source"):
            conn.execute(
                "ALTER TABLE lottery_draws ADD COLUMN source TEXT NOT NULL DEFAULT 'game'"
                " CHECK (source IN ('game', 'grant'))"
            )
        if not _column_exists(conn, "lottery_draws", "grant_id"):
            conn.execute(
                "ALTER TABLE lottery_draws ADD COLUMN grant_id INTEGER REFERENCES lottery_grants(id)"
            )
        conn.execute("PRAGMA user_version = 48")
        _assert_foreign_keys(conn)
        conn.execute("COMMIT")
        logger.info("v47 → v48 迁移完成：lottery_grants 与 lottery_draws.source/grant_id 已就绪")
    except Exception:
        _rollback(conn)
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def ensure_schema() -> None:
    path = db.current_path()
    conn = sqlite3.connect(str(path), isolation_level=None, timeout=20)
    try:
        conn.execute("PRAGMA busy_timeout=20000")
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        if version >= SCHEMA_VERSION:
            return
        if version == 0 and not _table_exists(conn, "users"):
            _create_fresh(conn)
            return
        if version < 2:
            _upgrade_v1(conn, path)
            return
        if version < 3:
            _upgrade_v2_to_v3(conn, path)
        if version < 4:
            _upgrade_v3_to_v4(conn, path)
        if version < 5:
            _upgrade_v4_to_v5(conn, path)
        if version < 6:
            _upgrade_v5_to_v6(conn, path)
        if version < 7:
            _upgrade_v6_to_v7(conn, path)
        if version < 8:
            _upgrade_v7_to_v8(conn, path)
        if version < 9:
            _upgrade_v8_to_v9(conn, path)
        if version < 10:
            _upgrade_v9_to_v10(conn, path)
        if version < 11:
            _upgrade_v10_to_v11(conn, path)
        if version < 12:
            _upgrade_v11_to_v12(conn, path)
        if version < 13:
            _upgrade_v12_to_v13(conn, path)
        if version < 14:
            _upgrade_v13_to_v14(conn, path)
        if version < 15:
            _upgrade_v14_to_v15(conn, path)
        if version < 16:
            _upgrade_v15_to_v16(conn, path)
        if version < 17:
            _upgrade_v16_to_v17(conn, path)
        if version < 18:
            _upgrade_v17_to_v18(conn, path)
        if version < 19:
            _upgrade_v18_to_v19(conn, path)
        if version < 20:
            _upgrade_v19_to_v20(conn, path)
        if version < 21:
            _upgrade_v20_to_v21(conn, path)
        if version < 22:
            _upgrade_v21_to_v22(conn, path)
        if version < 23:
            _upgrade_v22_to_v23(conn, path)
        if version < 24:
            _upgrade_v23_to_v24(conn, path)
        if version < 25:
            _upgrade_v24_to_v25(conn, path)
        if version < 26:
            _upgrade_v25_to_v26(conn, path)
        if version < 27:
            _upgrade_v26_to_v27(conn, path)
        if version < 28:
            _upgrade_v27_to_v28(conn, path)
        if version < 29:
            _upgrade_v28_to_v29(conn, path)
        if version < 30:
            _upgrade_v29_to_v30(conn, path)
        if version < 31:
            _upgrade_v30_to_v31(conn, path)
        if version < 32:
            _upgrade_v31_to_v32(conn, path)
        if version < 33:
            _upgrade_v32_to_v33(conn, path)
        if version < 34:
            _upgrade_v33_to_v34(conn, path)
        if version < 35:
            _upgrade_v34_to_v35(conn, path)
        if version < 36:
            _upgrade_v35_to_v36(conn, path)
        if version < 37:
            _upgrade_v36_to_v37(conn, path)
        if version < 38:
            _upgrade_v37_to_v38(conn, path)
        if version < 39:
            _upgrade_v38_to_v39(conn, path)
        if version < 40:
            _upgrade_v39_to_v40(conn, path)
        if version < 41:
            _upgrade_v40_to_v41(conn, path)
        if version < 42:
            _upgrade_v41_to_v42(conn, path)
        if version < 43:
            _upgrade_v42_to_v43(conn, path)
        if version < 44:
            _upgrade_v43_to_v44(conn, path)
        if version < 45:
            _upgrade_v44_to_v45(conn, path)
        if version < 46:
            _upgrade_v45_to_v46(conn, path)
        if version < 47:
            _upgrade_v46_to_v47(conn, path)
        if version < 48:
            _upgrade_v47_to_v48(conn, path)
    finally:
        conn.close()


if __name__ == "__main__":
    from app.config import settings

    ensure_schema()
    print(f"数据库已就绪：{settings.db_path}（schema {SCHEMA_VERSION}）")

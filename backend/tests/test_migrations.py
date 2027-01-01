"""迁移：v1/v2 库升级到 v3 不丢数据，全新库直接是 v3，重复执行幂等。"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from app import db as dbmod
from app import migrations
from app.migrations import SCHEMA_VERSION

STAMP = "2026-11-01T11:00:00+08:00"

V1_DDL = """
CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL CHECK (role IN ('admin', 'staff')),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    password_changed_at TEXT NOT NULL,
    last_login_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX ux_users_username ON users(username);
CREATE TABLE players (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id TEXT NOT NULL,
    nickname TEXT NOT NULL DEFAULT '',
    account TEXT NOT NULL DEFAULT '',
    remark TEXT NOT NULL DEFAULT '',
    deposit_cents INTEGER NOT NULL DEFAULT 0,
    games_played INTEGER NOT NULL DEFAULT 0 CHECK (games_played >= 0),
    creator_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE UNIQUE INDEX ux_players_game_id_alive ON players(game_id) WHERE deleted_at IS NULL;
CREATE TABLE batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (status IN ('open', 'closed')),
    opened_by INTEGER NOT NULL REFERENCES users(id),
    opened_at TEXT NOT NULL,
    closed_by INTEGER REFERENCES users(id),
    closed_at TEXT,
    session_count INTEGER, player_times INTEGER, tea_total_cents INTEGER,
    add_total_cents INTEGER, refund_total_cents INTEGER, deduct_total_cents INTEGER,
    transfer_out_total_cents INTEGER, transfer_count INTEGER,
    net_change_cents INTEGER, deposit_total_cents INTEGER
);
CREATE UNIQUE INDEX ux_batches_single_open ON batches(status) WHERE status = 'open';
CREATE TABLE sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL REFERENCES batches(id),
    name TEXT NOT NULL DEFAULT '',
    played_at TEXT NOT NULL,
    tea_fee_cents INTEGER NOT NULL CHECK (tea_fee_cents >= 0),
    note TEXT NOT NULL DEFAULT '',
    operator_id INTEGER NOT NULL REFERENCES users(id),
    player_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    player_id INTEGER NOT NULL REFERENCES players(id),
    batch_id INTEGER REFERENCES batches(id),
    session_id INTEGER REFERENCES sessions(id),
    reason TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    balance_before_cents INTEGER NOT NULL,
    balance_after_cents INTEGER NOT NULL,
    counterparty_player_id INTEGER REFERENCES players(id),
    transfer_group_id TEXT,
    operator_id INTEGER NOT NULL REFERENCES users(id),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE session_players (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    player_id INTEGER NOT NULL REFERENCES players(id),
    tea_fee_cents INTEGER NOT NULL CHECK (tea_fee_cents >= 0),
    balance_before_cents INTEGER NOT NULL,
    balance_after_cents INTEGER NOT NULL,
    ledger_id INTEGER REFERENCES ledger(id),
    UNIQUE (session_id, player_id)
);
CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    updated_by INTEGER REFERENCES users(id)
);
CREATE TABLE audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id),
    action TEXT NOT NULL,
    target_type TEXT,
    target_id TEXT,
    detail TEXT NOT NULL DEFAULT '',
    ip TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
PRAGMA user_version = 1;
"""


def build_v1(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.executescript(V1_DDL)
    conn.executemany(
        "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
        [
            ("shop_name", "极光电竞", STAMP),
            ("last_tea_cents", "300", STAMP),
            ("deposit_low_cents", "3000", STAMP),
            ("deposit_high_cents", "6000", STAMP),
        ],
    )
    conn.execute(
        "INSERT INTO users (username, password_hash, display_name, role, is_active,"
        " password_changed_at, created_at, updated_at)"
        " VALUES ('jg-boss', 'x', '店长', 'admin', 1, ?, ?, ?)",
        (STAMP, STAMP, STAMP),
    )
    conn.execute(
        "INSERT INTO players (game_id, deposit_cents, games_played, creator_id, created_at, updated_at)"
        " VALUES ('jg001', 4700, 1, 1, ?, ?)",
        (STAMP, STAMP),
    )
    conn.execute(
        "INSERT INTO batches (label, status, opened_by, opened_at) VALUES ('早班', 'open', 1, ?)",
        (STAMP,),
    )
    conn.execute(
        "INSERT INTO sessions (batch_id, name, played_at, tea_fee_cents, operator_id,"
        " player_count, created_at) VALUES (1, '11月1日 第1局', ?, 300, 1, 1, ?)",
        (STAMP, STAMP),
    )
    conn.execute(
        "INSERT INTO ledger (player_id, batch_id, session_id, reason, amount_cents,"
        " balance_before_cents, balance_after_cents, operator_id, created_at)"
        " VALUES (1, 1, 1, 'normal_deduct', 300, 5000, 4700, 1, ?)",
        (STAMP,),
    )
    conn.execute(
        "INSERT INTO session_players (session_id, player_id, tea_fee_cents,"
        " balance_before_cents, balance_after_cents, ledger_id)"
        " VALUES (1, 1, 300, 5000, 4700, 1)"
    )
    conn.execute(
        "INSERT INTO audit_logs (user_id, action, created_at) VALUES (1, 'login', ?)",
        (STAMP,),
    )
    conn.commit()
    conn.close()


def test_upgrade_v1_keeps_data(tmp_path) -> None:
    path = tmp_path / "v1.db"
    build_v1(path)
    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert conn.execute("SELECT name FROM merchants WHERE id = 1").fetchone()[0] == "极光电竞"
            assert conn.execute("SELECT COUNT(*) FROM merchants WHERE is_system = 0").fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM merchants WHERE is_system = 1").fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
            assert conn.execute("SELECT merchant_id FROM users").fetchone()[0] == 1
            assert conn.execute("SELECT is_superadmin FROM users").fetchone()[0] == 0
            assert conn.execute("SELECT deposit_cents FROM players").fetchone()[0] == 4700
            assert conn.execute("SELECT merchant_id FROM ledger").fetchone()[0] == 1
            # v8 起不再有场次/班次，历史数据在迁移时清空
            assert conn.execute("SELECT COUNT(*) FROM session_players").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0] == 1
            assert (
                conn.execute(
                    "SELECT value FROM merchant_settings WHERE key = 'last_tea_cents'"
                ).fetchone()[0]
                == "300"
            )
            assert (
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='settings'"
                ).fetchone()
                is None
            )
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()

        backups = list((tmp_path / "backups").glob("pre-v2-*.db"))
        assert len(backups) == 1

        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("SELECT COUNT(*) FROM merchants WHERE is_system = 0").fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM merchants WHERE is_system = 1").fetchone()[0] == 1
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v2-*.db"))) == 1
    finally:
        dbmod.dispose()


LEGACY_SESSIONS_DDL = """
CREATE TABLE IF NOT EXISTS sessions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id   INTEGER NOT NULL REFERENCES merchants(id),
    batch_id      INTEGER NOT NULL REFERENCES batches(id),
    name          TEXT    NOT NULL DEFAULT '',
    played_at     TEXT    NOT NULL,
    tea_fee_cents INTEGER NOT NULL CHECK (tea_fee_cents >= 0),
    note          TEXT    NOT NULL DEFAULT '',
    operator_id   INTEGER NOT NULL REFERENCES users(id),
    player_count  INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT    NOT NULL
)
"""

LEGACY_LEDGER_DDL = """
CREATE TABLE IF NOT EXISTS ledger (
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


def _ddl_for(version: int) -> tuple[list[str], list[str]]:
    """用当前 DDL 拼出旧版本结构：<3 去超管，<4 去保管/分红，<5 去结算表，<6 去分红方式，<8 场次仍挂在班次上，<12 用旧 ledger 且去掉赠金/活动。"""
    statements = []
    for statement in migrations.TABLE_STATEMENTS:
        if version < 8 and "CREATE TABLE IF NOT EXISTS sessions" in statement:
            statement = LEGACY_SESSIONS_DDL
        if version < 12 and "CREATE TABLE IF NOT EXISTS ledger" in statement:
            statement = LEGACY_LEDGER_DDL
        if version < 12 and "recharge_campaigns" in statement:
            continue
        if version < 13 and "CREATE TABLE IF NOT EXISTS ledger" in statement:
            statement = statement.replace(", 'bonus_void'", "")
            statement = re.sub(
                r"^\s*reverses_ledger_id[^\n]*\n",
                "",
                statement,
                flags=re.MULTILINE,
            )
        if version < 4 and "cash_handovers" in statement:
            continue
        if version < 5 and "dividend_settlement" in statement:
            continue
        if version < 14 and "dividend_settlement_sessions" in statement:
            continue
        if version < 10 and ("tool_lists" in statement or "tool_items" in statement):
            continue
        if version < 19 and ("roster_configs" in statement or "roster_entries" in statement):
            continue
        if version < 36 and "CREATE TABLE IF NOT EXISTS roster_entries" in statement:
            statement = re.sub(
                r"^\s*(created_by|updated_by)[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 7 and "queue_entries" in statement:
            continue
        if version < 9 and "zj_" in statement:
            continue
        if version < 11:
            statement = re.sub(
                r"^\s*is_blacklisted[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 12:
            statement = re.sub(
                r"^\s*bonus_cents\s+INTEGER[^\n]*\n",
                "",
                statement,
                flags=re.MULTILINE,
            )
        if version < 29 and "CREATE TABLE IF NOT EXISTS sessions" in statement:
            statement = re.sub(
                r"^\s*match_image_(path|mime)\s+[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 37 and "CREATE TABLE IF NOT EXISTS sessions" in statement:
            statement = re.sub(
                r"^\s*external_game_id[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 32 and "CREATE TABLE IF NOT EXISTS sessions" in statement:
            statement = re.sub(
                r"^\s*skip_tea[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 39 and "CREATE TABLE IF NOT EXISTS players" in statement:
            statement = re.sub(
                r"^\s*purged_at[^\n]*\n", "", statement, flags=re.MULTILINE
            )
            statement = re.sub(
                r"(deleted_at\s+TEXT),\s*\n(\s*\))", r"\1\n\2", statement
            )
        if version < 45 and "CREATE TABLE IF NOT EXISTS merchants" in statement:
            statement = re.sub(
                r"^\s*deleted_at\s+TEXT\s*\n", "", statement, flags=re.MULTILINE
            )
            statement = re.sub(
                r"(updated_at\s+TEXT\s+NOT NULL),\s*\n(\s*\))", r"\1\n\2", statement
            )
        if version < 44 and "CREATE TABLE IF NOT EXISTS merchants" in statement:
            statement = re.sub(
                r"^\s*login_code\s+TEXT,\s*\n", "", statement, flags=re.MULTILINE
            )
        if version < 40 and "honor_configs" in statement:
            continue
        if version < 46 and any(
            t in statement
            for t in ("lottery_configs", "lottery_prizes", "lottery_draws")
        ):
            continue
        if version < 47 and "ix_lottery_draws_merchant_player_day" in statement:
            continue
        if version < 47 and "CREATE TABLE IF NOT EXISTS lottery_configs" in statement:
            statement = re.sub(
                r"^\s*max_draws_per_day[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 47 and "CREATE TABLE IF NOT EXISTS lottery_draws" in statement:
            statement = re.sub(
                r"^\s*draw_seq[^\n]*\n", "", statement, flags=re.MULTILINE
            )
            statement = statement.replace(
                "UNIQUE (merchant_id, player_id, lottery_day, draw_seq)",
                "UNIQUE (merchant_id, player_id, lottery_day)",
            )
        if version < 48 and (
            "CREATE TABLE IF NOT EXISTS lottery_grants" in statement
            or "ix_lottery_grants_" in statement
        ):
            continue
        if version < 48 and "CREATE TABLE IF NOT EXISTS lottery_draws" in statement:
            statement = re.sub(
                r"^\s*(source|grant_id)[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 43 and "checkin_manual_days" in statement:
            continue
        if version < 42 and "honor_reactions" in statement:
            continue
        if version < 42 and "CREATE TABLE IF NOT EXISTS players" in statement:
            statement = re.sub(
                r"^\s*honor_motto[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 41 and "CREATE TABLE IF NOT EXISTS users" in statement:
            statement = re.sub(
                r"^\s*deleted_at[^\n]*\n", "", statement, flags=re.MULTILINE
            )
            statement = re.sub(
                r"(updated_at\s+TEXT\s+NOT NULL),\s*\n(\s*\))", r"\1\n\2", statement
            )
        if version < 28 and "CREATE TABLE IF NOT EXISTS players" in statement:
            statement = re.sub(
                r"^\s*account_updated_(by|at)[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 27 and ("workbench_tables" in statement or "ix_workbench_tables_merchant" in statement):
            continue
        if version < 27 and "CREATE TABLE IF NOT EXISTS sessions" in statement:
            statement = re.sub(
                r"^\s*(mode|settle_stake_cents)\s+[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 27 and "CREATE TABLE IF NOT EXISTS session_players" in statement:
            statement = re.sub(
                r"^\s*(side|settle_cents|settle_ledger_id)\s+[^\n]*\n",
                "",
                statement,
                flags=re.MULTILINE,
            )
        if version < 27 and "CREATE TABLE IF NOT EXISTS ledger" in statement:
            statement = statement.replace(
                ",\n                               'settle_win', 'settle_loss', 'settle_void_in', 'settle_void_out'",
                "",
            )
            statement = statement.replace(", 'settle_win', 'settle_void_in'", "")
        if version < 26 and "CREATE TABLE IF NOT EXISTS players" in statement:
            statement = re.sub(
                r"^\s*checkin_enrolled[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 25 and "checkin_" in statement:
            continue
        if version < 24 and ("player_comment" in statement or "ux_players_portal_token" in statement):
            continue
        if version < 24 and "CREATE TABLE IF NOT EXISTS players" in statement:
            statement = re.sub(
                r"^\s*portal_(token|code)[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 23 and "CREATE TABLE IF NOT EXISTS users" in statement:
            statement = re.sub(
                r"^\s*can_pay_salary[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 31 and "CREATE TABLE IF NOT EXISTS users" in statement:
            statement = re.sub(
                r"^\s*hide_in_dashboard[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 22 and "channel_finance_" in statement:
            continue
        if version < 21 and "CREATE TABLE IF NOT EXISTS players" in statement:
            statement = re.sub(
                r"^\s*custom_tea_cents[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 20 and "CREATE TABLE IF NOT EXISTS users" in statement:
            statement = re.sub(
                r"^\s*dividend_rate_percent[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 18:
            statement = re.sub(
                r"^\s*summary_operator_id[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 17:
            statement = re.sub(
                r"^\s*can_edit_ledger_operator[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 14:
            statement = re.sub(
                r"^\s*voided_(at|by)\s+[^\n]*\n", "", statement, flags=re.MULTILINE
            )
            statement = re.sub(
                r"^\s*void_note[^\n]*\n", "", statement, flags=re.MULTILINE
            )
            # 剥掉最后一列后，上一行留下的悬空逗号会让建表语句报错
            statement = re.sub(r",\s*\n\)", "\n)", statement)
        if version < 15 and "salary_payments" in statement:
            continue
        if version < 15:
            statement = re.sub(
                r"^\s*salary_player_id[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 34 and "ux_users_salary_quick_token" in statement:
            continue
        if version == 34 and "CREATE TABLE IF NOT EXISTS users" in statement:
            statement = statement.replace(
                "salary_pay_method   TEXT    NOT NULL DEFAULT 'deposit'",
                "salary_pay_method   TEXT    NOT NULL DEFAULT 'wechat'",
            )
        if version < 34 and "CREATE TABLE IF NOT EXISTS users" in statement:
            statement = re.sub(
                r"^\s*salary_quick_token[^\n]*\n",
                "",
                statement,
                flags=re.MULTILINE,
            )
        if version < 33 and "CREATE TABLE IF NOT EXISTS users" in statement:
            statement = re.sub(
                r"^\s*salary_pay_method[^\n]*\n(?:\s*CHECK[^\n]*\n)?",
                "",
                statement,
                flags=re.MULTILINE,
            )
        if version < 33 and "CREATE TABLE IF NOT EXISTS salary_payments" in statement:
            statement = statement.replace(
                "player_id       INTEGER REFERENCES players(id),",
                "player_id       INTEGER NOT NULL REFERENCES players(id),",
            )
            statement = re.sub(
                r"^\s*pay_method[^\n]*\n(?:\s*CHECK[^\n]*\n)?",
                "",
                statement,
                flags=re.MULTILINE,
            )
            statement = re.sub(
                r"^\s*paid_by[^\n]*\n",
                "",
                statement,
                flags=re.MULTILINE,
            )
        if version < 16 and "CREATE TABLE IF NOT EXISTS sessions" in statement:
            statement = re.sub(
                r"^\s*voided_(at|by)\s+[^\n]*\n", "", statement, flags=re.MULTILINE
            )
            statement = re.sub(
                r"^\s*void_note[^\n]*\n", "", statement, flags=re.MULTILINE
            )
            statement = re.sub(r",(\s*\n\s*\))", r"\1", statement)
        if version < 16 and "CREATE TABLE IF NOT EXISTS ledger" in statement:
            statement = statement.replace(", 'session_void'", "")
        if version < 3:
            statement = re.sub(
                r"^\s*is_system\s+INTEGER[^\n]*\n", "", statement, flags=re.MULTILINE
            )
            statement = re.sub(
                r"^\s*is_superadmin\s+INTEGER[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        if version < 4:
            statement = re.sub(
                r"^\s*custodian_user_id[^\n]*\n", "", statement, flags=re.MULTILINE
            )
            statement = re.sub(
                r"^\s*dividend_rate_percent[^\n]*\n",
                "",
                statement,
                flags=re.MULTILINE,
            )
        if version < 6:
            statement = re.sub(
                r"^\s*dividend_mode\s+TEXT[^\n]*\n\s*CHECK \(dividend_mode[^\n]*\n",
                "",
                statement,
                flags=re.MULTILINE,
            )
            statement = re.sub(
                r"^\s*dividend_fixed_cents[^\n]*\n", "", statement, flags=re.MULTILINE
            )
        statements.append(statement)
    indexes = [
        item
        for item in migrations.INDEX_STATEMENTS
        if not (version < 3 and "ux_merchants_system" in item)
        and not (version < 9 and "zj_" in item)
        and not (version < 34 and "ux_users_salary_quick_token" in item)
    ]
    if version < 44:
        indexes.append("CREATE UNIQUE INDEX IF NOT EXISTS ux_users_username ON users(username)")
    else:
        indexes.extend(migrations.MERCHANT_LOGIN_CODE_INDEX_STATEMENTS)
    if version >= 45:
        indexes = [
            item
            for item in indexes
            if "ux_merchants_name" not in item and "ux_merchants_login_code" not in item
        ]
        indexes.extend(migrations.MERCHANT_DELETED_AT_INDEX_STATEMENTS)
    return statements, indexes


def _build_old_db(path: Path, version: int) -> None:
    statements, indexes = _ddl_for(version)
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.executescript(
            ";\n".join(statements + indexes)
            + f";\nPRAGMA user_version = {version};"
        )
        conn.execute(
            "INSERT INTO merchants (name, note, status, created_at, updated_at)"
            " VALUES ('老商家', '', 'active', ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (merchant_id, username, password_hash, display_name, role,"
            " is_active, password_changed_at, created_at, updated_at)"
            " VALUES (1, 'old-boss', 'x', '老店长', 'admin', 1, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        if version >= 3:
            conn.execute(
                "INSERT INTO players (merchant_id, game_id, deposit_cents, games_played,"
                " creator_id, created_at, updated_at)"
                " VALUES (1, '老玩家', 900, 0, 1, ?, ?)",
                (STAMP, STAMP),
            )
            conn.execute(
                "INSERT INTO batches (merchant_id, label, status, opened_by, opened_at,"
                " closed_by, closed_at, session_count, player_times, tea_total_cents,"
                " add_total_cents, refund_total_cents, deduct_total_cents,"
                " transfer_out_total_cents, transfer_count, net_change_cents,"
                " deposit_total_cents)"
                " VALUES (1, '旧班次', 'closed', 1, ?, 1, ?, 0, 0, 0, 1000, 0, 100,"
                " 0, 0, 900, 900)",
                (STAMP, STAMP),
            )
            conn.executemany(
                "INSERT INTO ledger (merchant_id, player_id, batch_id, reason,"
                " amount_cents, balance_before_cents, balance_after_cents,"
                " operator_id, created_at) VALUES (1, 1, 1, ?, ?, ?, ?, 1, ?)",
                [
                    ("add_deposit", 1000, 0, 1000, STAMP),
                    ("manual_deduct", 100, 1000, 900, STAMP),
                ],
            )
        conn.commit()
    finally:
        conn.close()


def test_upgrade_v2_adds_v3_and_v4(tmp_path) -> None:
    path = tmp_path / "v2.db"
    _build_old_db(path, 2)
    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            columns = {
                row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()
            }
            assert "is_superadmin" in columns
            assert (
                conn.execute("SELECT is_superadmin FROM users WHERE username='old-boss'").fetchone()[0]
                == 0
            )
            assert conn.execute("SELECT COUNT(*) FROM merchants WHERE is_system = 1").fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM merchants WHERE is_system = 0").fetchone()[0] == 1
            assert conn.execute("SELECT custodian_user_id FROM merchants WHERE id=1").fetchone()[0] == 1
            assert _table_exists(path, "cash_handovers")
            assert _table_exists(path, "dividend_settlements")
            assert _table_exists(path, "dividend_settlement_batches")
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v3-*.db"))) == 1
        assert len(list((tmp_path / "backups").glob("pre-v4-*.db"))) == 1
        assert len(list((tmp_path / "backups").glob("pre-v5-*.db"))) == 1
        assert len(list((tmp_path / "backups").glob("pre-v6-*.db"))) == 1

        # 幂等：再跑一次不新增商家、不再备份
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v6-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v3_converts_manual_deduct_and_adds_custody(tmp_path) -> None:
    path = tmp_path / "v3.db"
    _build_old_db(path, 3)
    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            reasons = {
                row[0] for row in conn.execute("SELECT DISTINCT reason FROM ledger").fetchall()
            }
            assert reasons == {"add_deposit", "refund"}
            # v8 起取消班次，历史班次在迁移时清空
            assert conn.execute("SELECT COUNT(*) FROM batches").fetchone()[0] == 0
            assert conn.execute("SELECT custodian_user_id FROM merchants WHERE id=1").fetchone()[0] == 1
            rate = conn.execute(
                "SELECT value FROM merchant_settings WHERE merchant_id=1 AND key='dividend_rate_percent'"
            ).fetchone()
            assert rate == ("50",)
            batch_columns = {
                row[1] for row in conn.execute("PRAGMA table_info(batches)").fetchall()
            }
            assert "dividend_rate_percent" in batch_columns
            assert "dividend_mode" in batch_columns
            assert "dividend_fixed_cents" in batch_columns
            assert _table_exists(path, "cash_handovers")
            assert _table_exists(path, "dividend_settlements")
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v4-*.db"))) == 1
        assert len(list((tmp_path / "backups").glob("pre-v5-*.db"))) == 1
        assert len(list((tmp_path / "backups").glob("pre-v6-*.db"))) == 1
        assert list((tmp_path / "backups").glob("pre-v3-*.db")) == []
    finally:
        dbmod.dispose()


def test_upgrade_v4_adds_dividend_tables(tmp_path) -> None:
    path = tmp_path / "v4.db"
    _build_old_db(path, 4)
    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert _table_exists(path, "dividend_settlements")
            assert _table_exists(path, "dividend_settlement_batches")
            assert conn.execute("SELECT COUNT(*) FROM players").fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM batches").fetchone()[0] == 0
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v5-*.db"))) == 1
        assert len(list((tmp_path / "backups").glob("pre-v6-*.db"))) == 1
        assert list((tmp_path / "backups").glob("pre-v4-*.db")) == []
    finally:
        dbmod.dispose()


def test_upgrade_v5_adds_dividend_mode(tmp_path) -> None:
    path = tmp_path / "v5.db"
    _build_old_db(path, 5)
    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            columns = {
                row[1] for row in conn.execute("PRAGMA table_info(batches)").fetchall()
            }
            assert "dividend_mode" in columns
            assert "dividend_fixed_cents" in columns
            # 老班次按比例分红，固定金额 0，行为不变
            # 列还在（供历史数据/回滚用），但 v8 起班次数据已清空
            assert conn.execute("SELECT COUNT(*) FROM batches").fetchone()[0] == 0
            settings = dict(
                conn.execute(
                    "SELECT key, value FROM merchant_settings WHERE merchant_id=1"
                ).fetchall()
            )
            assert settings["dividend_mode"] == "percent"
            assert settings["dividend_fixed_cents"] == "0"
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v6-*.db"))) == 1
        assert list((tmp_path / "backups").glob("pre-v5-*.db")) == []

        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v6-*.db"))) == 1
    finally:
        dbmod.dispose()


def _table_exists(path: Path, name: str) -> bool:
    conn = sqlite3.connect(path)
    try:
        return (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
            ).fetchone()
            is not None
        )
    finally:
        conn.close()


def test_upgrade_v6_adds_queue_table(tmp_path) -> None:
    path = tmp_path / "v6.db"
    _build_old_db(path, 6)
    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            columns = {
                row[1] for row in conn.execute("PRAGMA table_info(queue_entries)").fetchall()
            }
            assert {"game_id", "status", "operator_id", "created_at"} <= columns
            assert conn.execute("SELECT COUNT(*) FROM queue_entries").fetchone()[0] == 0
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v7-*.db"))) == 1
        assert list((tmp_path / "backups").glob("pre-v6-*.db")) == []

        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v7-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v8_adds_zhanji_tables(tmp_path) -> None:
    """v8 → v9 只新增查战绩五张表，既有账号/玩家数据原样保留。"""
    path = tmp_path / "v8.db"
    _build_old_db(path, 8)
    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            for table in (
                "zj_users",
                "zj_batches",
                "zj_batch_players",
                "zj_queries",
                "zj_grants",
            ):
                assert _table_exists(path, table)
            assert conn.execute("SELECT COUNT(*) FROM zj_users").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM players").fetchone()[0] == 1
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()

        assert len(list((tmp_path / "backups").glob("pre-v9-*.db"))) == 1

        # 幂等：再跑一次不重复备份
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v9-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v9_adds_tool_lists(tmp_path) -> None:
    path = tmp_path / "v9.db"
    _build_old_db(path, 9)
    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert _table_exists(path, "tool_lists")
            assert _table_exists(path, "roster_configs")
            assert _table_exists(path, "roster_entries")
            roster_cols = {
                row[1] for row in conn.execute("PRAGMA table_info(roster_entries)").fetchall()
            }
            assert "created_by" in roster_cols
            assert "updated_by" in roster_cols
            assert _table_exists(path, "channel_finance_configs")
            assert _table_exists(path, "channel_finance_entries")
            assert _table_exists(path, "channel_finance_vouchers")
            assert _table_exists(path, "tool_items")
            names = [
                row[0]
                for row in conn.execute(
                    "select name from tool_lists order by sort_order"
                ).fetchall()
            ]
            assert names == ["打手", "免茶水", "每天up", "免押金"]
            assert conn.execute("SELECT COUNT(*) FROM tool_items").fetchone()[0] == 17
            assert (
                conn.execute(
                    "SELECT COUNT(*) FROM tool_items WHERE content = '江南'"
                ).fetchone()[0]
                == 1
            )
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v10-*.db"))) == 1

        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v10-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v10_adds_player_blacklist(tmp_path) -> None:
    path = tmp_path / "v10.db"
    _build_old_db(path, 10)
    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            columns = {
                row[1] for row in conn.execute("PRAGMA table_info(players)").fetchall()
            }
            assert "is_blacklisted" in columns
            assert (
                conn.execute(
                    "SELECT is_blacklisted FROM players WHERE game_id='老玩家'"
                ).fetchone()[0]
                == 0
            )
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v11-*.db"))) == 1

        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v11-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v11_adds_bonus_and_campaigns(tmp_path) -> None:
    path = tmp_path / "v11.db"
    _build_old_db(path, 11)
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            "INSERT INTO sessions (merchant_id, name, played_at, tea_fee_cents, note,"
            " operator_id, player_count, created_at)"
            " VALUES (1, '迁移前场次', ?, 100, '', 1, 1, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO session_players (session_id, player_id, tea_fee_cents,"
            " balance_before_cents, balance_after_cents, ledger_id)"
            " VALUES (1, 1, 100, 1000, 900, 2)"
        )
        conn.commit()
    finally:
        conn.close()
    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            player_columns = {
                row[1] for row in conn.execute("PRAGMA table_info(players)").fetchall()
            }
            assert "bonus_cents" in player_columns
            assert conn.execute("SELECT bonus_cents FROM players").fetchone()[0] == 0

            ledger_columns = {
                row[1] for row in conn.execute("PRAGMA table_info(ledger)").fetchall()
            }
            assert {"bonus_amount_cents", "deposit_after_cents", "bonus_after_cents"} <= ledger_columns
            old_rows = conn.execute(
                "SELECT bonus_amount_cents, deposit_after_cents, bonus_after_cents "
                "FROM ledger ORDER BY id"
            ).fetchall()
            assert old_rows == [(0, 1000, 0), (0, 900, 0)]
            assert conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0] == 2
            linked = conn.execute(
                "SELECT sp.ledger_id, l.reason FROM session_players sp "
                "JOIN ledger l ON l.id = sp.ledger_id"
            ).fetchone()
            assert linked == (2, "manual_deduct")
            assert _table_exists(path, "recharge_campaigns")
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()

        assert len(list((tmp_path / "backups").glob("pre-v12-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v12-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v12_adds_bonus_void(tmp_path) -> None:
    """v12 → v13：重建 ledger 加宽 reason 白名单、新增 reverses_ledger_id，历史行与赠金拆分原样保留。"""
    path = tmp_path / "v12.db"
    statements, indexes = _ddl_for(12)
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.executescript(
            ";\n".join(statements + indexes) + ";\nPRAGMA user_version = 12;"
        )
        conn.execute(
            "INSERT INTO merchants (name, note, status, created_at, updated_at)"
            " VALUES ('老商家', '', 'active', ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (merchant_id, username, password_hash, display_name, role,"
            " is_active, password_changed_at, created_at, updated_at)"
            " VALUES (1, 'boss', 'x', '店长', 'admin', 1, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO players (merchant_id, game_id, deposit_cents, bonus_cents,"
            " games_played, creator_id, created_at, updated_at)"
            " VALUES (1, '赠金玩家', 1000, 200, 0, 1, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO ledger (merchant_id, player_id, reason, amount_cents,"
            " balance_before_cents, balance_after_cents, bonus_amount_cents,"
            " deposit_after_cents, bonus_after_cents, operator_id, created_at)"
            " VALUES (1, 1, 'add_bonus', 200, 1000, 1200, 200, 1000, 200, 1, ?)",
            (STAMP,),
        )
        conn.commit()
        assert "reverses_ledger_id" not in {
            row[1] for row in conn.execute("PRAGMA table_info(ledger)").fetchall()
        }
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert "reverses_ledger_id" in {
                row[1] for row in conn.execute("PRAGMA table_info(ledger)").fetchall()
            }
            ddl = conn.execute(
                "SELECT sql FROM sqlite_master WHERE name = 'ledger'"
            ).fetchone()[0]
            assert "bonus_void" in ddl
            rows = conn.execute(
                "SELECT id, reason, bonus_amount_cents, deposit_after_cents,"
                " bonus_after_cents, reverses_ledger_id FROM ledger ORDER BY id"
            ).fetchall()
            assert rows == [(1, "add_bonus", 200, 1000, 200, None)]
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()

        assert len(list((tmp_path / "backups").glob("pre-v13-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v13-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v13_claims_settled_sessions(tmp_path) -> None:
    """v13 → v14：历史结算按场次回填认领，结算之后补录的局必须留在待结算外。"""
    path = tmp_path / "v13.db"
    statements, indexes = _ddl_for(13)
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.executescript(
            ";\n".join(statements + indexes) + ";\nPRAGMA user_version = 13;"
        )
        conn.execute(
            "INSERT INTO merchants (name, note, status, created_at, updated_at)"
            " VALUES ('老商家', '', 'active', ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (merchant_id, username, password_hash, display_name, role,"
            " is_active, password_changed_at, created_at, updated_at)"
            " VALUES (1, 'boss', 'x', '店长', 'admin', 1, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        # 三局在结算之前创建（结算行确实付过钱），一局是结算之后补录进同一天的
        for index, played_at, created_at in (
            (1, "2026-11-01T10:00:00+08:00", "2026-11-01T10:00:00+08:00"),
            (2, "2026-11-02T10:00:00+08:00", "2026-11-02T10:00:00+08:00"),
            (3, "2026-11-03T10:00:00+08:00", "2026-11-03T10:00:00+08:00"),
            (4, "2026-11-02T18:00:00+08:00", "2026-11-07T09:00:00+08:00"),
        ):
            conn.execute(
                "INSERT INTO sessions (merchant_id, name, played_at, tea_fee_cents, note,"
                " operator_id, player_count, created_at)"
                " VALUES (1, ?, ?, 300, '', 1, 2, ?)",
                (f"第{index}局", played_at, created_at),
            )
        # 只存到日期的历史结算行，覆盖 11-01 ~ 11-03，实付 3 局
        conn.execute(
            "INSERT INTO dividend_settlements (merchant_id, user_id, username_snapshot,"
            " display_name_snapshot, period_start, period_end, session_count, player_times,"
            " tea_cents, dividend_cents, note, settled_by, created_at)"
            " VALUES (1, 1, 'boss', '店长', '2026-11-01', '2026-11-03', 3, 6, 1800, 900, '',"
            " 1, '2026-11-05T00:58:28+08:00')",
        )
        conn.commit()
        assert "dividend_settlement_sessions" not in {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            columns = {
                row[1]
                for row in conn.execute(
                    "PRAGMA table_info(dividend_settlements)"
                ).fetchall()
            }
            assert {"voided_at", "voided_by", "void_note"} <= columns
            claims = conn.execute(
                "SELECT settlement_id, session_id, tea_cents, voided_at"
                " FROM dividend_settlement_sessions ORDER BY session_id"
            ).fetchall()
            assert [row[1] for row in claims] == [1, 2, 3], "补录的第 4 局不该被认领"
            assert all(row[0] == 1 and row[2] == 600 and row[3] is None for row in claims)
            # 历史结算的金额与区间一个字都不动
            assert conn.execute(
                "SELECT period_start, period_end, session_count, dividend_cents"
                " FROM dividend_settlements WHERE id = 1"
            ).fetchone() == ("2026-11-01", "2026-11-03", 3, 900)
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()

        assert len(list((tmp_path / "backups").glob("pre-v14-*.db"))) == 1
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert (
                conn.execute("SELECT COUNT(*) FROM dividend_settlement_sessions").fetchone()[0]
                == 3
            )
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v14-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_v15_to_v16_migration_preserves_ledger_and_enables_session_void(tmp_path) -> None:
    path = tmp_path / "v15.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(15)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 15")
        conn.execute(
            "INSERT INTO merchants (name, note, status, created_at, updated_at)"
            " VALUES ('老商家', '', 'active', ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (merchant_id, username, password_hash, display_name, role,"
            " is_active, password_changed_at, created_at, updated_at)"
            " VALUES (1, 'boss', 'x', '店长', 'admin', 1, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO players (merchant_id, game_id, deposit_cents, bonus_cents,"
            " games_played, creator_id, created_at, updated_at)"
            " VALUES (1, '玩家甲', 700, 0, 1, 1, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO sessions (merchant_id, name, played_at, tea_fee_cents, note,"
            " operator_id, player_count, created_at)"
            " VALUES (1, '第1局', ?, 300, '', 1, 1, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO ledger (id, merchant_id, player_id, session_id, reason,"
            " amount_cents, balance_before_cents, balance_after_cents, bonus_amount_cents,"
            " deposit_after_cents, bonus_after_cents, operator_id, note, created_at)"
            " VALUES (10, 1, 1, NULL, 'add_deposit', 1000, 0, 1000, 0, 1000, 0, 1, '', ?),"
            " (11, 1, 1, 1, 'normal_deduct', 300, 1000, 700, 0, 700, 0, 1, '', ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO session_players (session_id, player_id, tea_fee_cents,"
            " balance_before_cents, balance_after_cents, ledger_id)"
            " VALUES (1, 1, 300, 1000, 700, 11)"
        )
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            sess_cols = {
                row[1] for row in conn.execute("PRAGMA table_info(sessions)").fetchall()
            }
            assert {"voided_at", "voided_by", "void_note"} <= sess_cols
            # 原流水行与 ID 全部保留
            assert conn.execute(
                "SELECT id, reason, amount_cents FROM ledger ORDER BY id"
            ).fetchall() == [(10, "add_deposit", 1000), (11, "normal_deduct", 300)]
            # 新 CHECK 允许插入 session_void（含 0 分与赠金拆分）
            conn.execute(
                "INSERT INTO ledger (merchant_id, player_id, session_id, reason,"
                " amount_cents, balance_before_cents, balance_after_cents, bonus_amount_cents,"
                " deposit_after_cents, bonus_after_cents, reverses_ledger_id, operator_id,"
                " note, created_at)"
                " VALUES (1, 1, 1, 'session_void', 300, 700, 1000, 0, 1000, 0, 11, 1, '撤回', ?)",
                (STAMP,),
            )
            conn.commit()
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()

        assert len(list((tmp_path / "backups").glob("pre-v16-*.db"))) == 1
        # 幂等：再跑一次不重复备份不报错
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v16-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v16_adds_can_edit_ledger_operator(tmp_path) -> None:
    """v16 → v17 仅给 users 加 can_edit_ledger_operator 列，默认 0，非破坏且幂等。"""
    path = tmp_path / "v16.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(16)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 16")
        conn.execute(
            "INSERT INTO merchants (name, note, status, created_at, updated_at)"
            " VALUES ('老商家', '', 'active', ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (merchant_id, username, password_hash, display_name, role,"
            " is_active, password_changed_at, created_at, updated_at)"
            " VALUES (1, 'old-boss', 'x', '老店长', 'admin', 1, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.commit()
    finally:
        conn.close()
    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            cols = {
                row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()
            }
            assert "can_edit_ledger_operator" in cols
            assert (
                conn.execute("SELECT can_edit_ledger_operator FROM users").fetchone()[0]
                == 0
            )
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v17-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v17-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v17_adds_summary_operator_id(tmp_path) -> None:
    """v17 → v18 仅给 ledger 加可空列 summary_operator_id，原流水完整保留且幂等。"""
    path = tmp_path / "v17.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(17)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 17")
        conn.execute(
            "INSERT INTO merchants (name, note, status, created_at, updated_at)"
            " VALUES ('老商家', '', 'active', ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (merchant_id, username, password_hash, display_name, role,"
            " is_active, can_edit_ledger_operator, password_changed_at, created_at, updated_at)"
            " VALUES (1, 'old-boss', 'x', '老店长', 'admin', 1, 1, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO players (merchant_id, game_id, deposit_cents, bonus_cents,"
            " games_played, creator_id, created_at, updated_at)"
            " VALUES (1, '玩家甲', 6000, 0, 0, 1, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO ledger (id, merchant_id, player_id, reason, amount_cents,"
            " balance_before_cents, balance_after_cents, bonus_amount_cents,"
            " deposit_after_cents, bonus_after_cents, operator_id, note, created_at)"
            " VALUES (10, 1, 1, 'add_deposit', 6000, 0, 6000, 0, 6000, 0, 1, '', ?)",
            (STAMP,),
        )
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            cols = {
                row[1] for row in conn.execute("PRAGMA table_info(ledger)").fetchall()
            }
            assert "summary_operator_id" in cols
            assert conn.execute(
                "SELECT operator_id, summary_operator_id FROM ledger WHERE id = 10"
            ).fetchone() == (1, None)
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v18-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v18-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v18_to_v19_seeds_jiguang_only(tmp_path) -> None:
    """v18 → v19：新增报名名单表，且只对「极光电竞」预置 54 条初始名单，其他商家留空。"""
    path = tmp_path / "v18_roster.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(18)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 18")
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at) "
            "VALUES (1, '极光电竞', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at) "
            "VALUES (2, '面包人', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert _table_exists(path, "roster_configs")
            assert _table_exists(path, "roster_entries")
            roster_cols = {
                row[1] for row in conn.execute("PRAGMA table_info(roster_entries)").fetchall()
            }
            assert "created_by" in roster_cols
            assert "updated_by" in roster_cols
            assert _table_exists(path, "channel_finance_configs")
            assert _table_exists(path, "channel_finance_entries")
            assert _table_exists(path, "channel_finance_vouchers")
            assert conn.execute(
                "SELECT title FROM roster_configs WHERE merchant_id = 1"
            ).fetchone() == ("极光杯 S2 报名名单",)
            assert conn.execute(
                "SELECT COUNT(*) FROM roster_entries WHERE merchant_id = 1"
            ).fetchone()[0] == 54
            assert conn.execute(
                "SELECT game_id, rank_text FROM roster_entries WHERE merchant_id = 1 ORDER BY sort_order LIMIT 1"
            ).fetchone() == ("yuumi", "千分")
            assert conn.execute(
                "SELECT COUNT(*) FROM roster_entries WHERE merchant_id = 2"
            ).fetchone()[0] == 0
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v19-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v19-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v19_to_v20_adds_user_dividend_rate(tmp_path) -> None:
    """v19 → v20：users 增加可空列 dividend_rate_percent，既有账号默认 NULL（跟随全店默认）。"""
    path = tmp_path / "v19_rate.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(19)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 19")
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at) "
            "VALUES (1, '测试店', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (merchant_id, username, password_hash, display_name, role, "
            "is_active, password_changed_at, created_at, updated_at) "
            "VALUES (1, 'boss', 'x', '店长', 'admin', 1, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.commit()
        assert "dividend_rate_percent" not in {
            row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()
        }
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            cols = {
                row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()
            }
            assert "dividend_rate_percent" in cols
            assert conn.execute(
                "SELECT dividend_rate_percent FROM users WHERE username = 'boss'"
            ).fetchone() == (None,)
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v20-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v20-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v20_adds_player_custom_tea_cents(tmp_path) -> None:
    """v20 → v21：players 增加可空列 custom_tea_cents，既有玩家默认 NULL（跟随本局默认）。"""
    path = tmp_path / "v20_custom_tea.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(20)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 20")
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at) "
            "VALUES (1, '测试店', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, "
            "is_active, password_changed_at, created_at, updated_at) "
            "VALUES (1, 1, 'boss', 'x', '店长', 'admin', 1, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO players (id, merchant_id, game_id, deposit_cents, bonus_cents, "
            "games_played, creator_id, created_at, updated_at) "
            "VALUES (1, 1, '老玩家', 5000, 0, 3, 1, ?, ?)",
            (STAMP, STAMP),
        )
        conn.commit()
        assert "custom_tea_cents" not in {
            row[1] for row in conn.execute("PRAGMA table_info(players)").fetchall()
        }
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            cols = {
                row[1] for row in conn.execute("PRAGMA table_info(players)").fetchall()
            }
            assert "custom_tea_cents" in cols
            assert conn.execute(
                "SELECT custom_tea_cents FROM players WHERE id = 1"
            ).fetchone() == (None,)
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v21-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v21-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v21_adds_channel_finance_tables(tmp_path) -> None:
    """v21 → v22：新增频道收支三张表（config / entries / vouchers），既有数据不变且不回填历史发薪。"""
    path = tmp_path / "v21_channel_finance.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(21)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 21")
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at) "
            "VALUES (1, '测试店', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, "
            "is_active, password_changed_at, created_at, updated_at) "
            "VALUES (1, 1, 'boss', 'x', '店长', 'admin', 1, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO players (id, merchant_id, game_id, deposit_cents, bonus_cents, "
            "games_played, creator_id, created_at, updated_at) "
            "VALUES (1, 1, '工资钱包', 5000, 0, 0, 1, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO salary_payments (merchant_id, user_id, player_id, amount_cents, "
            "wage_date, period_start, period_end, batch_id, note, created_at) "
            "VALUES (1, 1, 1, 5000, '2026-12-06', '2026-12-06T08:00:00', '2026-12-07T08:00:00', "
            "'b1', '历史工资', ?)",
            (STAMP,),
        )
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert _table_exists(path, "channel_finance_configs")
            assert _table_exists(path, "channel_finance_entries")
            assert _table_exists(path, "channel_finance_vouchers")
            # 明确不回填历史发工资
            assert conn.execute("SELECT COUNT(*) FROM channel_finance_entries").fetchone()[0] == 0
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v22-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v22-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v22_adds_can_pay_salary_and_backfills_existing_admins(tmp_path) -> None:
    """v22 → v23：users 增加 can_pay_salary，存量门店管理员自动置 1，店员与超管保持 0。"""
    path = tmp_path / "v22_pay_salary.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(22)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 22")
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at) "
            "VALUES (1, '测试店', '', 'active', 0, ?, ?), (2, '平台管理', '', 'active', 1, ?, ?)",
            (STAMP, STAMP, STAMP, STAMP),
        )
        conn.executemany(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, "
            "is_active, is_superadmin, password_changed_at, created_at, updated_at) "
            "VALUES (?, ?, ?, 'x', ?, ?, 1, ?, ?, ?, ?)",
            [
                (1, 1, "boss", "店长", "admin", 0, STAMP, STAMP, STAMP),
                (2, 1, "clerk", "店员", "staff", 0, STAMP, STAMP, STAMP),
                (3, 2, "root", "超管", "admin", 1, STAMP, STAMP, STAMP),
            ],
        )
        conn.commit()
        assert "can_pay_salary" not in {
            row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()
        }
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            rows = dict(
                conn.execute("SELECT username, can_pay_salary FROM users").fetchall()
            )
            assert rows == {"boss": 1, "clerk": 0, "root": 0}
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v23-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v23-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v23_to_v24_adds_player_portal(tmp_path) -> None:
    """v23 → v24：players 新增可空 portal_token/portal_code 列并建玩家评论墙两表，非破坏且幂等。"""
    path = tmp_path / "v23.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(23)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 23")
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at) "
            "VALUES (1, '测试店', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, "
            "is_active, is_superadmin, can_pay_salary, password_changed_at, created_at, updated_at) "
            "VALUES (1, 1, 'boss', 'x', '店长', 'admin', 1, 0, 1, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO players (id, merchant_id, game_id, deposit_cents, bonus_cents, "
            "games_played, creator_id, created_at, updated_at) "
            "VALUES (1, 1, '玩家甲', 3000, 0, 2, 1, ?, ?)",
            (STAMP, STAMP),
        )
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            pcols = {
                row[1] for row in conn.execute("PRAGMA table_info(players)").fetchall()
            }
            assert "portal_token" in pcols
            assert "portal_code" in pcols
            assert conn.execute(
                "SELECT game_id, portal_token, portal_code FROM players WHERE id = 1"
            ).fetchone() == ("玩家甲", None, None)
            assert _table_exists(path, "player_comments")
            assert _table_exists(path, "player_comment_likes")
            assert _table_exists(path, "checkin_configs")
            assert _table_exists(path, "checkin_rewards")
            assert _table_exists(path, "workbench_tables")
            assert _table_exists(path, "player_groups")
            assert _table_exists(path, "player_group_members")
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v24-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v24-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v24_to_v25_adds_checkin_tables(tmp_path) -> None:
    """v24 → v25：仅新增 checkin_configs 与 checkin_rewards 两张表，非破坏且幂等。"""
    path = tmp_path / "v24.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(24)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 24")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert _table_exists(path, "checkin_configs")
            assert _table_exists(path, "checkin_rewards")
            assert _table_exists(path, "workbench_tables")
            assert _table_exists(path, "player_groups")
            assert _table_exists(path, "player_group_members")
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v25-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v25-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v25_to_v26_adds_player_checkin_enrollment(tmp_path) -> None:
    """v25 → v26：players 新增 checkin_enrolled / checkin_enrolled_on 列，非破坏且幂等。"""
    path = tmp_path / "v25.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(25)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute("PRAGMA user_version = 25")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            cols = {row[1] for row in conn.execute("PRAGMA table_info(players)").fetchall()}
            assert "checkin_enrolled" in cols
            assert "checkin_enrolled_on" in cols
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v26-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v26-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v26_to_v27_adds_settle_mode_and_workbench(tmp_path) -> None:
    """v26 → v27：扩展 sessions/session_players/ledger 并新增 workbench_tables，保留历史流水且幂等。"""
    path = tmp_path / "v26.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(26)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '测试商家', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role,"
            " is_active, is_superadmin, password_changed_at, created_at, updated_at)"
            " VALUES (1, 1, 'boss', 'h', '店长', 'admin', 1, 0, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO players (id, merchant_id, game_id, deposit_cents, creator_id, created_at, updated_at)"
            " VALUES (1, 1, 'P1', 5000, 1, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO ledger (id, merchant_id, player_id, reason, amount_cents,"
            " balance_before_cents, balance_after_cents, deposit_after_cents, operator_id, created_at)"
            " VALUES (1, 1, 1, 'add_deposit', 5000, 0, 5000, 5000, 1, ?)",
            (STAMP,),
        )
        conn.execute("PRAGMA user_version = 26")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            sess_cols = {row[1] for row in conn.execute("PRAGMA table_info(sessions)").fetchall()}
            sp_cols = {row[1] for row in conn.execute("PRAGMA table_info(session_players)").fetchall()}
            assert "mode" in sess_cols
            assert "settle_stake_cents" in sess_cols
            assert {"side", "settle_cents", "settle_ledger_id"} <= sp_cols
            assert _table_exists(path, "workbench_tables")
            assert _table_exists(path, "player_groups")
            assert _table_exists(path, "player_group_members")
            row = conn.execute(
                "SELECT reason, amount_cents, deposit_after_cents FROM ledger WHERE id = 1"
            ).fetchone()
            assert row == ("add_deposit", 5000, 5000)
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v27-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v27-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v27_to_v28_adds_account_maintainer_and_backfills(tmp_path) -> None:
    """v27 → v28：players 新增段位维护人与时间列，按审计记录与创建人回填历史已填段位玩家且幂等。"""
    path = tmp_path / "v27.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(27)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '测试商家', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role,"
            " is_active, is_superadmin, password_changed_at, created_at, updated_at)"
            " VALUES (1, 1, 'boss', 'h', '店长', 'admin', 1, 0, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role,"
            " is_active, is_superadmin, password_changed_at, created_at, updated_at)"
            " VALUES (2, 1, 'boss2', 'h', '二店长', 'admin', 1, 0, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        # P1 有审计记录（user_id=2 修改）；P2 无审计记录回退为 creator_id=1；P3 无段位不回填
        conn.execute(
            "INSERT INTO players (id, merchant_id, game_id, account, deposit_cents, creator_id, created_at, updated_at)"
            " VALUES (1, 1, 'P1', '钻石中单', 0, 1, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO players (id, merchant_id, game_id, account, deposit_cents, creator_id, created_at, updated_at)"
            " VALUES (2, 1, 'P2', '翡翠打野', 0, 1, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO players (id, merchant_id, game_id, account, deposit_cents, creator_id, created_at, updated_at)"
            " VALUES (3, 1, 'P3', '', 0, 1, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO audit_logs (merchant_id, user_id, action, target_type, target_id, detail, ip, created_at)"
            " VALUES (1, 2, 'update_player', 'player', '1', '修改玩家 P1', '', '2026-11-02T12:00:00+08:00')"
        )
        conn.execute("PRAGMA user_version = 27")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            cols = {row[1] for row in conn.execute("PRAGMA table_info(players)").fetchall()}
            assert {"account_updated_by", "account_updated_at"} <= cols
            rows = conn.execute(
                "SELECT id, account_updated_by, account_updated_at FROM players ORDER BY id"
            ).fetchall()
            assert rows == [
                (1, 2, "2026-11-02T12:00:00+08:00"),
                (2, 1, STAMP),
                (3, None, None),
            ]
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v28-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v28-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v28_to_v29_adds_session_match_image(tmp_path) -> None:
    """v28 → v29：sessions 新增战绩图路径与 MIME 列，历史场次保留且迁移幂等。"""
    path = tmp_path / "v28.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(28)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '测试商家', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role,"
            " is_active, is_superadmin, password_changed_at, created_at, updated_at)"
            " VALUES (1, 1, 'boss', 'h', '店长', 'admin', 1, 0, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO sessions (id, merchant_id, name, played_at, tea_fee_cents, operator_id, player_count, created_at)"
            " VALUES (1, 1, '第 1 场', ?, 200, 1, 10, ?)",
            (STAMP, STAMP),
        )
        conn.execute("PRAGMA user_version = 28")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            sess_cols = {row[1] for row in conn.execute("PRAGMA table_info(sessions)").fetchall()}
            assert {"match_image_path", "match_image_mime"} <= sess_cols
            row = conn.execute(
                "SELECT name, match_image_path, match_image_mime FROM sessions WHERE id = 1"
            ).fetchone()
            assert row == ("第 1 场", None, None)
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v29-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v29-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v29_to_v30_seeds_jiguang_website_url(tmp_path) -> None:
    """v29 → v30：只给「极光电竞」回填默认官网地址，其余商家留空，重复执行幂等。"""
    path = tmp_path / "v29.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(29)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (2, '其他门店', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute("PRAGMA user_version = 29")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            rows = conn.execute(
                "SELECT merchant_id, value FROM merchant_settings WHERE key = 'website_url' ORDER BY merchant_id"
            ).fetchall()
            assert rows == [(1, "https://jg.mwdec25.cn/")]
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v30-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v30-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v30_to_v31_backfills_gongzi_hide_in_dashboard(tmp_path) -> None:
    """v30 → v31：users 新增 hide_in_dashboard，自动为 gongzi/发工资 开启，其余账号默认关闭，且重复执行幂等。"""
    path = tmp_path / "v30.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(30)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, password_changed_at, created_at, updated_at)"
            " VALUES (1, 1, 'meitian', 'h', '每天', 'admin', 1, 0, 1, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, password_changed_at, created_at, updated_at)"
            " VALUES (2, 1, 'gongzi', 'h', '发工资', 'admin', 1, 0, 1, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute("PRAGMA user_version = 30")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            rows = conn.execute(
                "SELECT username, hide_in_dashboard FROM users ORDER BY id"
            ).fetchall()
            assert rows == [("meitian", 0), ("gongzi", 1)]
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v31-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v31-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v31_to_v32_adds_session_skip_tea(tmp_path) -> None:
    """v31 → v32：sessions 新增 skip_tea 列，存量场次默认 0，且重复执行幂等。"""
    path = tmp_path / "v31.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(31)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, hide_in_dashboard, password_changed_at, created_at, updated_at)"
            " VALUES (1, 1, 'meitian', 'h', '每天', 'admin', 1, 0, 1, 0, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO sessions (id, merchant_id, name, played_at, tea_fee_cents, mode, settle_stake_cents, note, operator_id, player_count, created_at)"
            " VALUES (1, 1, '第1局', ?, 300, 'settle', 3000, '', 1, 10, ?)",
            (STAMP, STAMP),
        )
        conn.execute("PRAGMA user_version = 31")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            sess_cols = {
                row[1] for row in conn.execute("PRAGMA table_info(sessions)").fetchall()
            }
            assert "skip_tea" in sess_cols
            assert conn.execute("SELECT skip_tea FROM sessions WHERE id = 1").fetchone()[0] == 0
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v32-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v32-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v32_to_v33_supports_wechat_salary(tmp_path) -> None:
    """v32 → v33：users 新增 salary_pay_method，重建 salary_payments 支持微信转账并回填 paid_by，完整保留历史记录且幂等。"""
    path = tmp_path / "v32.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(32)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, hide_in_dashboard, password_changed_at, created_at, updated_at)"
            " VALUES (1, 1, 'gz', 'h', '发工资', 'admin', 1, 0, 1, 1, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, hide_in_dashboard, password_changed_at, created_at, updated_at)"
            " VALUES (2, 1, 'qiqi', 'h', '七七', 'staff', 1, 0, 0, 0, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO players (id, merchant_id, game_id, deposit_cents, bonus_cents, games_played, creator_id, created_at, updated_at)"
            " VALUES (1, 1, '历史工资号', 5000, 0, 0, 1, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO ledger (id, merchant_id, player_id, reason, amount_cents, balance_before_cents, balance_after_cents, bonus_amount_cents, deposit_after_cents, bonus_after_cents, operator_id, created_at)"
            " VALUES (10, 1, 1, 'add_deposit', 5000, 0, 5000, 0, 5000, 0, 1, ?)",
            (STAMP,),
        )
        conn.execute(
            "INSERT INTO salary_payments (id, merchant_id, user_id, player_id, amount_cents, wage_date, period_start, period_end, batch_id, ledger_entry_id, note, created_at)"
            " VALUES (7, 1, 2, 1, 5000, '2026-12-19', '2026-12-19T08:00:00', '2026-12-20T08:00:00', 'b-hist', 10, '历史工资', ?)",
            (STAMP,),
        )
        conn.execute("PRAGMA user_version = 32")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            user_cols = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
            assert "salary_pay_method" in user_cols
            # v35 回调未绑定押金账户的存量账号为 deposit
            assert conn.execute("SELECT salary_pay_method FROM users WHERE id = 2").fetchone()[0] == "deposit"

            sp_info = {row[1]: row for row in conn.execute("PRAGMA table_info(salary_payments)").fetchall()}
            assert "pay_method" in sp_info
            assert "paid_by" in sp_info
            assert sp_info["player_id"][3] == 0  # nullable

            hist = conn.execute(
                "SELECT id, player_id, pay_method, paid_by, amount_cents FROM salary_payments WHERE id = 7"
            ).fetchone()
            assert hist == (7, 1, "deposit", 1, 5000)

            # 新表可直接写入 player_id=NULL 的微信转账记录
            conn.execute(
                "INSERT INTO salary_payments (merchant_id, user_id, player_id, pay_method, amount_cents, wage_date, period_start, period_end, batch_id, ledger_entry_id, paid_by, note, created_at)"
                " VALUES (1, 2, NULL, 'wechat', 3000, '2026-12-20', '2026-12-20T08:00:00', '2026-12-21T08:00:00', 'b-wx', NULL, 1, '微信发薪', ?)",
                (STAMP,),
            )
            conn.commit()
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v33-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v33-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v33_to_v34_quick_token_and_default_wechat(tmp_path) -> None:
    """v33 → v34：users 新增 salary_quick_token 唯一索引，未绑定押金账户的存量账号默认切换为 wechat，已绑定保持 deposit。"""
    path = tmp_path / "v33.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(33)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, hide_in_dashboard, salary_pay_method, password_changed_at, created_at, updated_at)"
            " VALUES (1, 1, 'gz', 'h', '发工资', 'admin', 1, 0, 1, 1, 'deposit', ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO players (id, merchant_id, game_id, deposit_cents, bonus_cents, games_played, creator_id, created_at, updated_at)"
            " VALUES (1, 1, '老店员工资号', 1000, 0, 0, 1, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, hide_in_dashboard, salary_player_id, salary_pay_method, password_changed_at, created_at, updated_at)"
            " VALUES (2, 1, 'bound', 'h', '已绑定店员', 'staff', 1, 0, 0, 0, 1, 'deposit', ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, hide_in_dashboard, salary_player_id, salary_pay_method, password_changed_at, created_at, updated_at)"
            " VALUES (3, 1, 'unbound', 'h', '未绑定店员', 'staff', 1, 0, 0, 0, NULL, 'deposit', ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute("PRAGMA user_version = 33")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            user_cols = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
            assert "salary_quick_token" in user_cols
            rows = conn.execute(
                "SELECT id, salary_pay_method FROM users ORDER BY id"
            ).fetchall()
            # 全量升级至 v35 后，未绑定账号默认回调为 deposit
            assert rows == [(1, "deposit"), (2, "deposit"), (3, "deposit")]
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v34-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v34-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v34_to_v35_restores_default_deposit(tmp_path) -> None:
    """v34 → v35：未绑定押金账户的账号默认回调为 deposit，已绑定保持 deposit，幂等。"""
    path = tmp_path / "v34.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(34)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, hide_in_dashboard, salary_pay_method, password_changed_at, created_at, updated_at)"
            " VALUES (1, 1, 'gz', 'h', '发工资', 'admin', 1, 0, 1, 1, 'wechat', ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO players (id, merchant_id, game_id, deposit_cents, bonus_cents, games_played, creator_id, created_at, updated_at)"
            " VALUES (1, 1, '老店员工资号', 1000, 0, 0, 1, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, hide_in_dashboard, salary_player_id, salary_pay_method, password_changed_at, created_at, updated_at)"
            " VALUES (2, 1, 'bound', 'h', '已绑定店员', 'staff', 1, 0, 0, 0, 1, 'deposit', ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, hide_in_dashboard, salary_player_id, salary_pay_method, password_changed_at, created_at, updated_at)"
            " VALUES (3, 1, 'unbound', 'h', '未绑定店员', 'staff', 1, 0, 0, 0, NULL, 'wechat', ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute("PRAGMA user_version = 34")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            rows = conn.execute(
                "SELECT id, salary_pay_method FROM users ORDER BY id"
            ).fetchall()
            assert rows == [(1, "deposit"), (2, "deposit"), (3, "deposit")]
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v35-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v35-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v35_to_v36_adds_roster_operator_and_backfills_from_audit(tmp_path) -> None:
    """v35 → v36：roster_entries 新增 created_by / updated_by 并从历史 audit_logs 自动回填，幂等。"""
    path = tmp_path / "v35.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(35)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, hide_in_dashboard, salary_pay_method, password_changed_at, created_at, updated_at)"
            " VALUES (1, 1, 'admin', 'h', '店长', 'admin', 1, 0, 1, 0, 'deposit', ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, hide_in_dashboard, salary_pay_method, password_changed_at, created_at, updated_at)"
            " VALUES (2, 1, 'staff1', 'h', '小美', 'staff', 1, 0, 0, 0, 'deposit', ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO roster_entries (id, merchant_id, sort_order, game_id, rank_text, role_text, extra_values, created_at, updated_at)"
            " VALUES (10, 1, 0, '选手A', '大师', '中单', '{}', ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO roster_entries (id, merchant_id, sort_order, game_id, rank_text, role_text, extra_values, created_at, updated_at)"
            " VALUES (11, 1, 1, '历史无审计', '翡翠', '打野', '{}', ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO audit_logs (merchant_id, user_id, action, target_type, target_id, detail, ip, created_at)"
            " VALUES (1, 2, 'roster_entry_create', 'roster_entry', '10', '新增', '', ?)",
            (STAMP,),
        )
        conn.execute(
            "INSERT INTO audit_logs (merchant_id, user_id, action, target_type, target_id, detail, ip, created_at)"
            " VALUES (1, 1, 'roster_entry_update', 'roster_entry', '10', '编辑', '', ?)",
            (STAMP,),
        )
        conn.execute("PRAGMA user_version = 35")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            rows = conn.execute(
                "SELECT id, created_by, updated_by FROM roster_entries ORDER BY id"
            ).fetchall()
            assert rows == [(10, 2, 1), (11, None, None)]
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v36-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v36-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v36_to_v37_adds_external_game_id(tmp_path) -> None:
    """v36 → v37：sessions 新增可空列 external_game_id 及部分索引，幂等。"""
    path = tmp_path / "v36.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(36)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, hide_in_dashboard, salary_pay_method, password_changed_at, created_at, updated_at)"
            " VALUES (1, 1, 'admin', 'h', '店长', 'admin', 1, 0, 1, 0, 'deposit', ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO sessions (id, merchant_id, name, played_at, tea_fee_cents, mode, settle_stake_cents, skip_tea, note, operator_id, player_count, created_at)"
            " VALUES (1, 1, '旧局', ?, 300, 'settle', 3000, 0, '', 1, 10, ?)",
            (STAMP, STAMP),
        )
        conn.execute("PRAGMA user_version = 36")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            sess_cols = {
                row[1] for row in conn.execute("PRAGMA table_info(sessions)").fetchall()
            }
            assert "external_game_id" in sess_cols
            assert (
                conn.execute("SELECT external_game_id FROM sessions WHERE id = 1").fetchone()[0]
                is None
            )
            idx_names = {
                row[1] for row in conn.execute("PRAGMA index_list(sessions)").fetchall()
            }
            assert "ix_sessions_external_game" in idx_names
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v37-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v37-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v37_to_v38_adds_player_groups(tmp_path) -> None:
    """v37 → v38：新增 player_groups / player_group_members 两张表及索引，幂等。"""
    path = tmp_path / "v37.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(37)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, hide_in_dashboard, salary_pay_method, password_changed_at, created_at, updated_at)"
            " VALUES (1, 1, 'admin', 'h', '店长', 'admin', 1, 0, 1, 0, 'deposit', ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute("PRAGMA user_version = 37")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        assert _table_exists(path, "player_groups")
        assert _table_exists(path, "player_group_members")
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v38-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v38-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v38_to_v39_adds_player_purged_at(tmp_path) -> None:
    """v38 → v39：players 新增可空列 purged_at，保留既有玩家数据且幂等。"""
    path = tmp_path / "v38.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(38)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, hide_in_dashboard, salary_pay_method, password_changed_at, created_at, updated_at)"
            " VALUES (1, 1, 'admin', 'h', '店长', 'admin', 1, 0, 1, 0, 'deposit', ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO players (id, merchant_id, game_id, creator_id, created_at, updated_at, deleted_at)"
            " VALUES (1, 1, '老玩家', 1, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute("PRAGMA user_version = 38")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            cols = {row[1] for row in conn.execute("PRAGMA table_info(players)").fetchall()}
            assert "purged_at" in cols
            row = conn.execute(
                "SELECT game_id, deleted_at, purged_at FROM players WHERE id = 1"
            ).fetchone()
            assert row == ("老玩家", STAMP, None)
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v39-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v39-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v39_to_v40_adds_honor_configs(tmp_path) -> None:
    """v39 → v40：新增 honor_configs 表，幂等且保留既有数据。"""
    path = tmp_path / "v39.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(39)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute("PRAGMA user_version = 39")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        assert _table_exists(path, "honor_configs")
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v40-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v40-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v40_to_v41_adds_user_deleted_at(tmp_path) -> None:
    """v40 → v41：users 新增可空列 deleted_at，幂等且保留既有数据。"""
    path = tmp_path / "v40.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(40)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, hide_in_dashboard, salary_pay_method, password_changed_at, created_at, updated_at)"
            " VALUES (1, 1, 'old_staff', 'h', '老店员', 'staff', 0, 0, 0, 0, 'deposit', ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute("PRAGMA user_version = 40")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            cols = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
            assert "deleted_at" in cols
            row = conn.execute(
                "SELECT username, deleted_at FROM users WHERE id = 1"
            ).fetchone()
            assert row == ("old_staff", None)
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v41-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v41-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v41_to_v42_adds_honor_community(tmp_path) -> None:
    """v41 → v42：players 新增 honor_motto/honor_motto_updated_at，新增 honor_reactions 表，幂等非破坏。"""
    path = tmp_path / "v41.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(41)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role, is_active, is_superadmin, can_pay_salary, hide_in_dashboard, salary_pay_method, password_changed_at, created_at, updated_at)"
            " VALUES (1, 1, 'boss', 'h', '店长', 'admin', 1, 0, 1, 0, 'deposit', ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO players (id, merchant_id, game_id, deposit_cents, bonus_cents, games_played, creator_id, created_at, updated_at)"
            " VALUES (1, 1, '老玩家', 1000, 0, 5, 1, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute("PRAGMA user_version = 41")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        assert _table_exists(path, "honor_reactions")
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            cols = {row[1] for row in conn.execute("PRAGMA table_info(players)").fetchall()}
            assert "honor_motto" in cols
            assert "honor_motto_updated_at" in cols
            row = conn.execute(
                "SELECT game_id, honor_motto, honor_motto_updated_at FROM players WHERE id = 1"
            ).fetchone()
            assert row == ("老玩家", "", None)
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v42-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v42-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_upgrade_v42_to_v43_adds_checkin_manual_days(tmp_path) -> None:
    """v42 → v43：新增 checkin_manual_days 表，幂等非破坏。"""
    path = tmp_path / "v42.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(42)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute("PRAGMA user_version = 42")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        assert _table_exists(path, "checkin_manual_days")
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v43-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v43-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_v43_to_v44_migration(tmp_path) -> None:
    """v43 → v44：merchants.login_code 回填 + users 改为按商家局部唯一用户名索引，幂等非破坏。"""
    path = tmp_path / "v43.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(43)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.executemany(
            "INSERT INTO merchants (id, name, note, status, is_system, created_at, updated_at)"
            " VALUES (?, ?, '', 'active', ?, ?, ?)",
            [
                (1, "极光电竞", 0, STAMP, STAMP),
                (2, "小鸭电竞", 0, STAMP, STAMP),
                (3, "平台管理", 1, STAMP, STAMP),
            ],
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role,"
            " is_active, is_superadmin, password_changed_at, created_at, updated_at, deleted_at)"
            " VALUES (1, 1, 'qiqi', 'hash', '七七', 'staff', 1, 0, ?, ?, ?, ?)",
            (STAMP, STAMP, STAMP, STAMP),
        )
        conn.execute("PRAGMA user_version = 43")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            codes = dict(
                conn.execute("SELECT id, login_code FROM merchants ORDER BY id").fetchall()
            )
            assert codes == {1: "jg", 2: "m2", 3: "platform"}
            idx_names = {
                row[1]
                for row in conn.execute("PRAGMA index_list(users)").fetchall()
            }
            assert "ux_users_username" not in idx_names
            assert "ux_users_merchant_username" in idx_names
            # 同名账号允许跨商家插入，且已删除账号不占位
            conn.execute(
                "INSERT INTO users (merchant_id, username, password_hash, display_name, role,"
                " is_active, is_superadmin, password_changed_at, created_at, updated_at)"
                " VALUES (1, 'qiqi', 'hash2', '新七七', 'staff', 1, 0, ?, ?, ?)",
                (STAMP, STAMP, STAMP),
            )
            conn.execute(
                "INSERT INTO users (merchant_id, username, password_hash, display_name, role,"
                " is_active, is_superadmin, password_changed_at, created_at, updated_at)"
                " VALUES (2, 'qiqi', 'hash3', '小鸭七七', 'staff', 1, 0, ?, ?, ?)",
                (STAMP, STAMP, STAMP),
            )
            conn.commit()
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v44-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v44-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_v44_to_v45_migration(tmp_path) -> None:
    """v44 → v45：merchants 增加 deleted_at 并重建局部唯一索引释放已归档商家名称与编码。"""
    path = tmp_path / "v44.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(44)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, login_code, created_at, updated_at)"
            " VALUES (1, '小羊电竞', '', 'disabled', 0, 'xy', ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute("PRAGMA user_version = 44")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            # 归档商家后可立即复用相同商家名与 login_code
            conn.execute(
                "UPDATE merchants SET deleted_at = ? WHERE id = 1", (STAMP,)
            )
            conn.execute(
                "INSERT INTO merchants (id, name, note, status, is_system, login_code, created_at, updated_at)"
                " VALUES (2, '小羊电竞', '', 'active', 0, 'xy', ?, ?)",
                (STAMP, STAMP),
            )
            conn.commit()
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v45-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v45-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_v45_to_v46_migration(tmp_path) -> None:
    """v45 → v46：新增 lottery_configs / lottery_prizes / lottery_draws 表，幂等非破坏。"""
    path = tmp_path / "v45.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(45)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, login_code, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, 'jg', ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute("PRAGMA user_version = 45")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        assert _table_exists(path, "lottery_configs")
        assert _table_exists(path, "lottery_prizes")
        assert _table_exists(path, "lottery_draws")
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            assert conn.execute("SELECT COUNT(*) FROM lottery_prizes").fetchone()[0] == 0
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v46-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v46-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_v46_to_v47_migration(tmp_path) -> None:
    """v46 → v47：lottery_configs 新增 max_draws_per_day，lottery_draws 重建新增 draw_seq 并保留历史行与 ID。"""
    path = tmp_path / "v46.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(46)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, login_code, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, 'jg', ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role,"
            " is_active, is_superadmin, password_changed_at, created_at, updated_at)"
            " VALUES (1, 1, 'admin', 'h', '店长', 'admin', 1, 0, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO players (id, merchant_id, game_id, deposit_cents, games_played, creator_id, created_at, updated_at)"
            " VALUES (1, 1, '旧玩家', 0, 1, 1, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO lottery_configs (merchant_id, enabled, min_games, reset_hour, show_probability, show_winners, updated_at)"
            " VALUES (1, 1, 7, 0, 1, 1, ?)",
            (STAMP,),
        )
        conn.execute(
            "INSERT INTO lottery_prizes (id, merchant_id, slot_index, name, prize_type, amount_cents, weight, enabled, stock_used, updated_at)"
            " VALUES (10, 1, 0, '谢谢参与', 'empty', 0, 10, 1, 0, ?)",
            (STAMP,),
        )
        conn.execute(
            "INSERT INTO lottery_draws (id, merchant_id, player_id, lottery_day, games_count, prize_id, slot_index,"
            " prize_name, prize_type, amount_cents, cost_cents, status, created_at)"
            " VALUES (99, 1, 1, '2026-12-31', 7, 10, 0, '谢谢参与', 'empty', 0, 0, 'fulfilled', ?)",
            (STAMP,),
        )
        conn.execute("PRAGMA user_version = 46")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            cfg_cols = {row[1] for row in conn.execute("PRAGMA table_info(lottery_configs)").fetchall()}
            assert "max_draws_per_day" in cfg_cols
            row = conn.execute(
                "SELECT id, draw_seq, prize_name FROM lottery_draws WHERE id = 99"
            ).fetchone()
            assert row == (99, 1, "谢谢参与")
            # 同一天允许 draw_seq=2
            conn.execute(
                "INSERT INTO lottery_draws (merchant_id, player_id, lottery_day, draw_seq, games_count, prize_id, slot_index,"
                " prize_name, prize_type, amount_cents, cost_cents, status, created_at)"
                " VALUES (1, 1, '2026-12-31', 2, 8, 10, 0, '谢谢参与', 'empty', 0, 0, 'fulfilled', ?)",
                (STAMP,),
            )
            # 同一天重复 draw_seq=2 必须报 UNIQUE 错误
            import pytest

            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO lottery_draws (merchant_id, player_id, lottery_day, draw_seq, games_count, prize_id, slot_index,"
                    " prize_name, prize_type, amount_cents, cost_cents, status, created_at)"
                    " VALUES (1, 1, '2026-12-31', 2, 8, 10, 0, '谢谢参与', 'empty', 0, 0, 'fulfilled', ?)",
                    (STAMP,),
                )
            conn.commit()
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v47-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v47-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_v47_to_v48_migration(tmp_path) -> None:
    """v47 → v48：新增 lottery_grants 表，lottery_draws 新增 source 与 grant_id 列，幂等非破坏。"""
    path = tmp_path / "v47.db"
    conn = sqlite3.connect(path)
    try:
        tables, indexes = _ddl_for(47)
        for statement in (*tables, *indexes):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO merchants (id, name, note, status, is_system, login_code, created_at, updated_at)"
            " VALUES (1, '极光电竞', '', 'active', 0, 'jg', ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO users (id, merchant_id, username, password_hash, display_name, role,"
            " is_active, is_superadmin, password_changed_at, created_at, updated_at)"
            " VALUES (1, 1, 'admin', 'h', '店长', 'admin', 1, 0, ?, ?, ?)",
            (STAMP, STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO players (id, merchant_id, game_id, deposit_cents, games_played, creator_id, created_at, updated_at)"
            " VALUES (1, 1, '旧玩家', 0, 1, 1, ?, ?)",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO lottery_prizes (id, merchant_id, slot_index, name, prize_type, amount_cents, weight, enabled, stock_used, updated_at)"
            " VALUES (10, 1, 0, '谢谢参与', 'empty', 0, 10, 1, 0, ?)",
            (STAMP,),
        )
        conn.execute(
            "INSERT INTO lottery_draws (id, merchant_id, player_id, lottery_day, draw_seq, games_count, prize_id, slot_index,"
            " prize_name, prize_type, amount_cents, cost_cents, status, created_at)"
            " VALUES (55, 1, 1, '2027-01-01', 1, 2, 10, 0, '谢谢参与', 'empty', 0, 0, 'fulfilled', ?)",
            (STAMP,),
        )
        conn.execute("PRAGMA user_version = 47")
        conn.commit()
    finally:
        conn.close()

    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        assert _table_exists(path, "lottery_grants")
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            row = conn.execute(
                "SELECT id, source, grant_id FROM lottery_draws WHERE id = 55"
            ).fetchone()
            assert row == (55, "game", None)
        finally:
            conn.close()
        assert len(list((tmp_path / "backups").glob("pre-v48-*.db"))) == 1
        dbmod.ensure_schema()
        assert len(list((tmp_path / "backups").glob("pre-v48-*.db"))) == 1
    finally:
        dbmod.dispose()


def test_fresh_database_is_v7(tmp_path) -> None:
    path = tmp_path / "fresh.db"
    dbmod.configure_db(path)
    try:
        dbmod.ensure_schema()
        conn = sqlite3.connect(path)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
            assert conn.execute("SELECT COUNT(*) FROM merchants WHERE is_system = 0").fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM merchants WHERE is_system = 1").fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM merchant_settings").fetchone()[0] == 6
            user_columns = {
                row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()
            }
            assert "is_superadmin" in user_columns
            assert "can_pay_salary" in user_columns
            assert "hide_in_dashboard" in user_columns
            assert "salary_pay_method" in user_columns
            assert "salary_quick_token" in user_columns
            assert "dividend_rate_percent" in user_columns
            sp_info = {
                row[1]: row for row in conn.execute("PRAGMA table_info(salary_payments)").fetchall()
            }
            assert "pay_method" in sp_info
            assert "paid_by" in sp_info
            assert sp_info["player_id"][3] == 0
            player_columns = {
                row[1] for row in conn.execute("PRAGMA table_info(players)").fetchall()
            }
            assert "custom_tea_cents" in player_columns
            assert "portal_token" in player_columns
            assert "portal_code" in player_columns
            assert "checkin_enrolled" in player_columns
            assert "checkin_enrolled_on" in player_columns
            assert "account_updated_by" in player_columns
            assert "account_updated_at" in player_columns
            sess_columns = {
                row[1] for row in conn.execute("PRAGMA table_info(sessions)").fetchall()
            }
            assert "match_image_path" in sess_columns
            assert "match_image_mime" in sess_columns
            assert "skip_tea" in sess_columns
            assert "external_game_id" in sess_columns
            assert _table_exists(path, "cash_handovers")
            assert _table_exists(path, "player_comments")
            assert _table_exists(path, "player_comment_likes")
            assert _table_exists(path, "checkin_configs")
            assert _table_exists(path, "checkin_rewards")
            assert _table_exists(path, "workbench_tables")
            assert _table_exists(path, "player_groups")
            assert _table_exists(path, "player_group_members")
            assert _table_exists(path, "dividend_settlements")
            assert _table_exists(path, "dividend_settlement_batches")
            assert _table_exists(path, "queue_entries")
            assert _table_exists(path, "tool_lists")
            assert _table_exists(path, "roster_configs")
            assert _table_exists(path, "roster_entries")
            roster_cols = {
                row[1] for row in conn.execute("PRAGMA table_info(roster_entries)").fetchall()
            }
            assert "created_by" in roster_cols
            assert "updated_by" in roster_cols
            assert _table_exists(path, "channel_finance_configs")
            assert _table_exists(path, "channel_finance_entries")
            assert _table_exists(path, "channel_finance_vouchers")
            assert conn.execute("SELECT COUNT(*) FROM tool_lists").fetchone()[0] == 4
            assert conn.execute("SELECT COUNT(*) FROM tool_items").fetchone()[0] == 17
            assert _table_exists(path, "honor_configs")
            assert _table_exists(path, "honor_reactions")
            assert _table_exists(path, "checkin_manual_days")
            assert _table_exists(path, "lottery_configs")
            assert _table_exists(path, "lottery_prizes")
            assert _table_exists(path, "lottery_draws")
            assert _table_exists(path, "lottery_grants")
            assert "honor_motto" in player_columns
            assert "honor_motto_updated_at" in player_columns
            assert _table_exists(path, "zj_users")
            assert _table_exists(path, "zj_batches")
            assert _table_exists(path, "zj_batch_players")
            assert _table_exists(path, "zj_queries")
            assert _table_exists(path, "zj_grants")
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        finally:
            conn.close()
    finally:
        dbmod.dispose()

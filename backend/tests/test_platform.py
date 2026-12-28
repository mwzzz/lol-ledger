"""开发者控制台：跨商家管理商家与账号，同时守住门店隔离。"""

from __future__ import annotations

from tests.conftest import DEFAULT_PASSWORD
from tests.test_players import new_player
from tests.test_sessions import create_session


def _new_merchant(
    client,
    headers,
    *,
    name: str = "极光电竞",
    admin_username: str = "jg-boss",
) -> dict:
    response = client.post(
        "/api/v1/platform/merchants",
        json={
            "name": name,
            "note": "测试开通",
            "admin_username": admin_username,
            "admin_password": DEFAULT_PASSWORD,
            "admin_display_name": "店长",
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _login(client, username: str, password: str = DEFAULT_PASSWORD):
    return client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )


def test_superadmin_sees_all_merchants_but_not_platform(client, superadmin_headers) -> None:
    rows = client.get("/api/v1/platform/merchants", headers=superadmin_headers).json()
    assert [row["name"] for row in rows] == ["默认商家"]
    assert rows[0]["user_count"] == 0
    assert rows[0]["status"] == "active"

    me = client.get("/api/v1/auth/me", headers=superadmin_headers).json()
    assert me["is_superadmin"] is True
    assert me["is_admin"] is False


def test_merchant_admin_cannot_use_platform(client, admin_headers) -> None:
    assert client.get("/api/v1/platform/merchants", headers=admin_headers).status_code == 403


def test_create_merchant_with_admin_then_login(client, superadmin_headers) -> None:
    body = _new_merchant(client, superadmin_headers)
    merchant = body["merchant"]
    assert merchant["name"] == "极光电竞"
    assert merchant["user_count"] == 1
    assert body["admin"]["username"] == "jg-boss"
    assert body["admin"]["role"] == "admin"
    assert body["admin"]["is_superadmin"] is False

    login = _login(client, "jg-boss")
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    staff_headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/v1/auth/me", headers=staff_headers).json()
    assert me["merchant"]["name"] == "极光电竞"
    assert me["is_admin"] is True
    assert client.get("/api/v1/overview", headers=staff_headers).status_code == 200

    listed = client.get("/api/v1/platform/merchants", headers=superadmin_headers).json()
    assert {row["name"] for row in listed} == {"默认商家", "极光电竞"}


def test_create_merchant_validation(client, superadmin_headers) -> None:
    duplicate = client.post(
        "/api/v1/platform/merchants",
        json={"name": "默认商家"},
        headers=superadmin_headers,
    )
    assert duplicate.status_code == 400
    assert "占用" in duplicate.json()["detail"]

    missing_password = client.post(
        "/api/v1/platform/merchants",
        json={"name": "只有用户名", "admin_username": "only-name"},
        headers=superadmin_headers,
    )
    assert missing_password.status_code == 400

    weak = client.post(
        "/api/v1/platform/merchants",
        json={
            "name": "弱密码店",
            "admin_username": "weak-boss",
            "admin_password": "12345678",
        },
        headers=superadmin_headers,
    )
    assert weak.status_code == 400
    assert "字母" in weak.json()["detail"]

    # 事务整体回滚：商家名不应该被占用
    assert (
        client.post(
            "/api/v1/platform/merchants",
            json={"name": "弱密码店"},
            headers=superadmin_headers,
        ).status_code
        == 201
    )


def test_same_username_allowed_across_merchants_with_code_login(
    client, superadmin_headers, admin
) -> None:
    # 1) platform 为系统保留编码，禁止业务商家占用
    reserved = client.post(
        "/api/v1/platform/merchants",
        json={"name": "伪装平台", "login_code": "platform"},
        headers=superadmin_headers,
    )
    assert reserved.status_code == 400
    assert "保留" in reserved.json()["detail"]

    # 2) 不同商家可使用相同用户名，并支持自定义 login_code
    created = client.post(
        "/api/v1/platform/merchants",
        json={
            "name": "小鸭电竞",
            "login_code": "xy",
            "admin_username": admin["username"],
            "admin_password": "DuckPass123",
            "admin_display_name": "鸭店长",
        },
        headers=superadmin_headers,
    )
    assert created.status_code == 201, created.text
    xy = created.json()["merchant"]
    assert xy["login_code"] == "xy"

    # 同商家内仍拒绝重复用户名
    dup_same = client.post(
        f"/api/v1/platform/merchants/{xy['id']}/users",
        json={
            "username": admin["username"],
            "password": DEFAULT_PASSWORD,
            "role": "staff",
        },
        headers=superadmin_headers,
    )
    assert dup_same.status_code == 400
    assert "已存在" in dup_same.json()["detail"]

    # 门店编码重复也被拦截
    dup_code = client.post(
        "/api/v1/platform/merchants",
        json={"name": "另一个小鸭", "login_code": "xy"},
        headers=superadmin_headers,
    )
    assert dup_code.status_code == 400
    assert "编码" in dup_code.json()["detail"]

    # 3) 公开 hint 接口只返回编码与店名，停用/不存在返回 404
    hint = client.get("/api/v1/auth/merchant-hint", params={"code": "xy"})
    assert hint.status_code == 200
    assert hint.json() == {"code": "xy", "name": "小鸭电竞", "is_platform": False}
    assert client.get("/api/v1/auth/merchant-hint", params={"code": "missing"}).status_code == 404

    # 4) 不带门店编码时，撞名返回 409 MERCHANT_REQUIRED 且不泄露任何店名
    clash = _login(client, admin["username"], DEFAULT_PASSWORD)
    assert clash.status_code == 409
    assert clash.json()["code"] == "MERCHANT_REQUIRED"
    assert "小鸭电竞" not in clash.json()["detail"]
    assert "默认商家" not in clash.json()["detail"]

    # 5) 带门店编码分别登录两家店，各进各店且返回 login_code
    login_m1 = client.post(
        "/api/v1/auth/login",
        json={
            "username": admin["username"],
            "password": DEFAULT_PASSWORD,
            "merchant_code": "m1",
        },
    )
    assert login_m1.status_code == 200, login_m1.text
    assert login_m1.json()["user"]["merchant"]["id"] == admin["merchant_id"]
    assert login_m1.json()["user"]["merchant"]["login_code"] == "m1"

    login_xy = client.post(
        "/api/v1/auth/login",
        json={
            "username": admin["username"],
            "password": "DuckPass123",
            "merchant_code": "xy",
        },
    )
    assert login_xy.status_code == 200, login_xy.text
    assert login_xy.json()["user"]["merchant"]["id"] == xy["id"]
    assert login_xy.json()["user"]["merchant"]["login_code"] == "xy"

    # 6) 门店 A 的输错密码限流不会锁死门店 B 的同名账号
    for _ in range(5):
        bad = client.post(
            "/api/v1/auth/login",
            json={
                "username": admin["username"],
                "password": "WrongPass123",
                "merchant_code": "xy",
            },
        )
        assert bad.status_code == 401
    locked = client.post(
        "/api/v1/auth/login",
        json={
            "username": admin["username"],
            "password": "DuckPass123",
            "merchant_code": "xy",
        },
    )
    assert locked.status_code == 429
    still_ok = client.post(
        "/api/v1/auth/login",
        json={
            "username": admin["username"],
            "password": DEFAULT_PASSWORD,
            "merchant_code": "m1",
        },
    )
    assert still_ok.status_code == 200

    # 7) 修改门店编码后，旧编码 hint 失效，新编码生效
    upd = client.patch(
        f"/api/v1/platform/merchants/{xy['id']}",
        json={"login_code": "duck"},
        headers=superadmin_headers,
    )
    assert upd.status_code == 200
    assert upd.json()["login_code"] == "duck"
    assert client.get("/api/v1/auth/merchant-hint", params={"code": "xy"}).status_code == 404
    assert client.get("/api/v1/auth/merchant-hint", params={"code": "duck"}).status_code == 200


def test_superadmin_platform_code_avoids_store_admin_clash(
    client, superadmin_headers, superadmin
) -> None:
    created = client.post(
        "/api/v1/platform/merchants",
        json={
            "name": "也有超管同名号的店",
            "login_code": "sstore",
            "admin_username": superadmin["username"],
            "admin_password": "StorePass123",
        },
        headers=superadmin_headers,
    )
    assert created.status_code == 201, created.text

    # 无编码撞名 -> 409
    assert _login(client, superadmin["username"], DEFAULT_PASSWORD).status_code == 409

    # 超管用 platform 登录仍不受影响
    sa_login = client.post(
        "/api/v1/auth/login",
        json={
            "username": superadmin["username"],
            "password": DEFAULT_PASSWORD,
            "merchant_code": "platform",
        },
    )
    assert sa_login.status_code == 200, sa_login.text
    assert sa_login.json()["user"]["is_superadmin"] is True

    # 门店管理员用 sstore 登录进入本店
    st_login = client.post(
        "/api/v1/auth/login",
        json={
            "username": superadmin["username"],
            "password": "StorePass123",
            "merchant_code": "sstore",
        },
    )
    assert st_login.status_code == 200, st_login.text
    assert st_login.json()["user"]["is_superadmin"] is False


def test_delete_disabled_merchant_hides_and_releases_name_and_code(
    client, superadmin_headers, admin
) -> None:
    created = client.post(
        "/api/v1/platform/merchants",
        json={
            "name": "小羊电竞",
            "login_code": "sheep",
            "admin_username": admin["username"],
            "admin_password": "SheepPass123",
        },
        headers=superadmin_headers,
    )
    assert created.status_code == 201, created.text
    sheep = created.json()["merchant"]

    # 营业中不可删除
    active_del = client.post(
        f"/api/v1/platform/merchants/{sheep['id']}/delete",
        json={"confirm_name": "小羊电竞"},
        headers=superadmin_headers,
    )
    assert active_del.status_code == 400
    assert "停用" in active_del.json()["detail"]

    # 停用后确认名不对不可删除
    assert (
        client.patch(
            f"/api/v1/platform/merchants/{sheep['id']}",
            json={"status": "disabled"},
            headers=superadmin_headers,
        ).status_code
        == 200
    )
    wrong_name = client.post(
        f"/api/v1/platform/merchants/{sheep['id']}/delete",
        json={"confirm_name": "写错了"},
        headers=superadmin_headers,
    )
    assert wrong_name.status_code == 400

    # 正确删除后从列表隐藏、专属链接 404、账号不可登录、且不再导致另一家同名号 409 撞名
    deleted = client.post(
        f"/api/v1/platform/merchants/{sheep['id']}/delete",
        json={"confirm_name": "小羊电竞"},
        headers=superadmin_headers,
    )
    assert deleted.status_code == 200, deleted.text
    listed = client.get("/api/v1/platform/merchants", headers=superadmin_headers).json()
    assert sheep["id"] not in [row["id"] for row in listed]
    assert client.get("/api/v1/auth/merchant-hint", params={"code": "sheep"}).status_code == 404
    assert (
        client.post(
            "/api/v1/auth/login",
            json={
                "username": admin["username"],
                "password": "SheepPass123",
                "merchant_code": "sheep",
            },
        ).status_code
        == 401
    )
    assert _login(client, admin["username"], DEFAULT_PASSWORD).status_code == 200

    # 释放后的商家名与编码可以立即复用
    recreated = client.post(
        "/api/v1/platform/merchants",
        json={"name": "小羊电竞", "login_code": "sheep"},
        headers=superadmin_headers,
    )
    assert recreated.status_code == 201, recreated.text
    assert recreated.json()["merchant"]["id"] != sheep["id"]
    assert recreated.json()["merchant"]["login_code"] == "sheep"


def test_manage_staff_accounts_across_merchants(client, superadmin_headers) -> None:
    merchant = _new_merchant(client, superadmin_headers)["merchant"]
    merchant_id = merchant["id"]

    users = client.get(
        f"/api/v1/platform/merchants/{merchant_id}/users", headers=superadmin_headers
    ).json()
    assert [row["username"] for row in users] == ["jg-boss"]

    created = client.post(
        f"/api/v1/platform/merchants/{merchant_id}/users",
        json={
            "username": "JG-01",
            "password": DEFAULT_PASSWORD,
            "display_name": "小美",
            "role": "staff",
        },
        headers=superadmin_headers,
    )
    assert created.status_code == 201, created.text
    staff = created.json()
    assert staff["username"] == "jg-01"
    assert staff["merchant_id"] == merchant_id

    staff_login = _login(client, "jg-01")
    assert staff_login.status_code == 200
    staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}
    assert client.get("/api/v1/overview", headers=staff_headers).status_code == 200

    renamed = client.patch(
        f"/api/v1/platform/users/{staff['id']}",
        json={"display_name": "小美2", "role": "admin"},
        headers=superadmin_headers,
    )
    assert renamed.status_code == 200
    assert renamed.json()["display_name"] == "小美2"
    assert renamed.json()["role"] == "admin"

    reset = client.post(
        f"/api/v1/platform/users/{staff['id']}/password",
        json={"new_password": "ResetPass123"},
        headers=superadmin_headers,
    )
    assert reset.status_code == 204
    assert client.get("/api/v1/overview", headers=staff_headers).status_code == 401
    assert _login(client, "jg-01", "ResetPass123").status_code == 200


def test_superadmin_can_disable_merchant_and_account(client, superadmin_headers) -> None:
    body = _new_merchant(client, superadmin_headers, name="会停用的店", admin_username="stop-boss")
    merchant_id = body["merchant"]["id"]

    created = client.post(
        f"/api/v1/platform/merchants/{merchant_id}/users",
        json={"username": "stop-01", "password": DEFAULT_PASSWORD, "role": "staff"},
        headers=superadmin_headers,
    )
    assert created.status_code == 201
    staff_id = created.json()["id"]
    assert _login(client, "stop-01").status_code == 200

    assert (
        client.patch(
            f"/api/v1/platform/users/{staff_id}",
            json={"is_active": False},
            headers=superadmin_headers,
        ).status_code
        == 200
    )
    assert _login(client, "stop-01").status_code == 401

    client.patch(
        f"/api/v1/platform/users/{staff_id}",
        json={"is_active": True},
        headers=superadmin_headers,
    )
    login = _login(client, "stop-boss")
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/api/v1/overview", headers=headers).status_code == 200

    disabled = client.patch(
        f"/api/v1/platform/merchants/{merchant_id}",
        json={"status": "disabled"},
        headers=superadmin_headers,
    )
    assert disabled.status_code == 200
    assert disabled.json()["status"] == "disabled"
    assert client.get("/api/v1/overview", headers=headers).status_code == 401
    assert "商家已停用" in _login(client, "stop-boss").json()["detail"]

    client.patch(
        f"/api/v1/platform/merchants/{merchant_id}",
        json={"status": "active"},
        headers=superadmin_headers,
    )
    assert _login(client, "stop-boss").status_code == 200


def test_last_admin_cannot_be_demoted_by_superadmin(client, superadmin_headers) -> None:
    body = _new_merchant(client, superadmin_headers, name="独苗店", admin_username="solo-boss")
    admin_id = body["admin"]["id"]

    demote = client.patch(
        f"/api/v1/platform/users/{admin_id}",
        json={"role": "staff"},
        headers=superadmin_headers,
    )
    assert demote.status_code == 400
    assert "管理员" in demote.json()["detail"]

    add = client.post(
        f"/api/v1/platform/merchants/{body['merchant']['id']}/users",
        json={
            "username": "solo-02",
            "password": DEFAULT_PASSWORD,
            "role": "admin",
        },
        headers=superadmin_headers,
    )
    assert add.status_code == 201
    assert (
        client.patch(
            f"/api/v1/platform/users/{admin_id}",
            json={"role": "staff"},
            headers=superadmin_headers,
        ).status_code
        == 200
    )


def test_superadmin_account_is_untouchable(client, superadmin_headers, superadmin, admin_headers) -> None:
    # 门店管理员改不了超管，也看不到
    assert (
        client.patch(
            f"/api/v1/users/{superadmin['id']}",
            json={"is_active": False},
            headers=admin_headers,
        ).status_code
        == 404
    )
    listed = client.get("/api/v1/users", headers=admin_headers).json()
    assert superadmin["id"] not in {row["id"] for row in listed}

    # 平台接口也不允许改超管自己（密码走「修改密码」）
    assert (
        client.patch(
            f"/api/v1/platform/users/{superadmin['id']}",
            json={"is_active": False},
            headers=superadmin_headers,
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/platform/users/{superadmin['id']}/password",
            json={"new_password": "Another123"},
            headers=superadmin_headers,
        ).status_code
        == 404
    )
    # 平台商家本身也不能被停用/改名
    assert (
        client.patch(
            f"/api/v1/platform/merchants/{superadmin['merchant_id']}",
            json={"status": "disabled"},
            headers=superadmin_headers,
        ).status_code
        == 404
    )


def test_platform_scoped_to_merchant(client, superadmin_headers) -> None:
    first = _new_merchant(client, superadmin_headers, name="甲店", admin_username="a-boss")[
        "merchant"
    ]
    second = _new_merchant(client, superadmin_headers, name="乙店", admin_username="b-boss")[
        "merchant"
    ]

    first_users = client.get(
        f"/api/v1/platform/merchants/{first['id']}/users", headers=superadmin_headers
    ).json()
    second_users = client.get(
        f"/api/v1/platform/merchants/{second['id']}/users", headers=superadmin_headers
    ).json()
    assert {row["username"] for row in first_users} == {"a-boss"}
    assert {row["username"] for row in second_users} == {"b-boss"}

    assert (
        client.get(
            "/api/v1/platform/merchants/9999/users", headers=superadmin_headers
        ).status_code
        == 404
    )


# ---------------------------------------------------------------- 清空商家经营数据
def _seed_shop(client, headers, admin_id: int, *, tag: str = "极光") -> int:
    """造一条完整链路：玩家 + 押金 + 一局 + 历史分红结算存档行。"""
    from app import db as dbmod
    from app.models import DividendSettlement, DividendSettlementSession, GameSession, User
    from app.timeutil import now_text

    player = new_player(client, headers, f"{tag}玩家")["id"]
    client.post(
        f"/api/v1/players/{player}/deposits",
        json={"amount_cents": 1000, "note": "开卡"},
        headers=headers,
    )
    sess = create_session(client, headers, [player], tea=300)
    with dbmod.write_session() as db:
        u = db.get(User, admin_id)
        gs = db.get(GameSession, sess["id"])
        assert u is not None and gs is not None
        stamp = now_text()
        ds = DividendSettlement(
            merchant_id=u.merchant_id,
            user_id=admin_id,
            username_snapshot=u.username,
            period_start=stamp,
            period_end=stamp,
            session_count=1,
            player_times=1,
            tea_cents=300,
            dividend_cents=150,
            settled_by=admin_id,
            created_at=stamp,
        )
        db.add(ds)
        db.flush()
        db.add(
            DividendSettlementSession(
                settlement_id=ds.id,
                session_id=gs.id,
                user_id=admin_id,
                merchant_id=u.merchant_id,
                tea_cents=300,
                created_at=stamp,
            )
        )
    return 0


def _purge(client, headers, merchant_id: int, name: str, note: str = ""):
    return client.post(
        f"/api/v1/platform/merchants/{merchant_id}/purge",
        json={"confirm_name": name, "note": note},
        headers=headers,
    )


def test_purge_preview_shows_scope(client, superadmin_headers, admin_headers, admin) -> None:
    _seed_shop(client, admin_headers, admin["id"])
    preview = client.get(
        "/api/v1/platform/merchants/1/purge-preview", headers=superadmin_headers
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["merchant"]["name"] == "默认商家"
    assert body["counts"]["players"] == 1
    assert body["counts"]["sessions"] == 1
    assert body["counts"]["settlements"] == 1
    assert body["counts"]["ledger"] >= 2
    assert body["deposit_total_cents"] == 700
    assert body["keep"] == {"accounts": True, "settings": True, "merchant": True}
    assert body["open_batch"] is None


def test_purge_requires_superadmin(client, admin_headers, admin) -> None:
    _seed_shop(client, admin_headers, admin["id"])
    assert (
        client.get(
            "/api/v1/platform/merchants/1/purge-preview", headers=admin_headers
        ).status_code
        == 403
    )
    assert _purge(client, admin_headers, 1, "默认商家").status_code == 403


def test_purge_rejects_wrong_name(client, superadmin_headers, admin_headers, admin) -> None:
    _seed_shop(client, admin_headers, admin["id"])
    response = _purge(client, superadmin_headers, 1, "默认商家 ")
    assert response.status_code == 200  # 首尾空格会被 strip

    _seed_shop(client, admin_headers, admin["id"])
    wrong = _purge(client, superadmin_headers, 1, "默认")
    assert wrong.status_code == 400
    assert "商家名不一致" in wrong.json()["detail"]
    still = client.get("/api/v1/players", headers=admin_headers).json()
    assert still["total"] >= 1


def test_purge_clears_target_and_keeps_everything_else(
    client, superadmin_headers, admin_headers, admin, admin_b_headers, admin_b, merchant_b
) -> None:
    _seed_shop(client, admin_headers, admin["id"], tag="极光")
    _seed_shop(client, admin_b_headers, admin_b["id"], tag="蜘蛛")

    response = _purge(client, superadmin_headers, 1, "默认商家", note="重来一季")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["counts"]["players"] == 1
    assert body["backup"].startswith("pre-purge-1-")
    assert body["backup"].endswith(".db")

    # 目标商家：业务数据清零，账号/设置/商家保留
    from sqlalchemy import func, select
    from app import db as dbmod
    from app.models import DividendSettlement, DividendSettlementSession

    assert client.get("/api/v1/players", headers=admin_headers).json()["total"] == 0
    assert client.get("/api/v1/sessions", headers=admin_headers).json()["total"] == 0
    with dbmod.read_session() as db:
        assert db.scalar(select(func.count()).select_from(DividendSettlement).where(DividendSettlement.merchant_id == 1)) == 0
        assert db.scalar(select(func.count()).select_from(DividendSettlementSession).where(DividendSettlementSession.merchant_id == 1)) == 0
    assert client.get("/api/v1/users", headers=admin_headers).status_code == 200
    assert client.get("/api/v1/settings", headers=admin_headers).json()["shop_name"] == "默认商家"
    overview = client.get("/api/v1/overview", headers=admin_headers).json()
    assert overview["player_count"] == 0
    assert overview["total_deposit_cents"] == 0
    assert overview["today"]["session_count"] == 0
    assert client.get("/api/v1/reconcile", headers=admin_headers).json()["ok"] is True

    # 另一个商家完全没被碰
    other = client.get("/api/v1/players", headers=admin_b_headers).json()
    assert other["total"] == 1
    assert client.get("/api/v1/sessions", headers=admin_b_headers).json()["total"] == 1

    # 清空后可以直接开局
    fresh = new_player(client, admin_headers, "重新开始")["id"]
    session = create_session(client, admin_headers, [fresh], tea=200)
    assert session["player_count"] == 1


def test_purge_handles_checkin_salary_honor_groups_and_deleted_users(
    client, superadmin_headers, admin_headers, admin
) -> None:
    """回归：存在签到奖励、手动补卡、发薪、荣誉榜表态、快捷分组、salary_player_id 与归档账号时，清空不报 FK 错误。"""
    from sqlalchemy import func, select
    from app import db as dbmod
    from app.models import (
        ChannelFinanceEntry,
        CheckinManualDay,
        CheckinReward,
        HonorReaction,
        LedgerEntry,
        PlayerGroup,
        PlayerGroupMember,
        SalaryPayment,
        User,
    )
    from app.timeutil import now_text

    player_id = new_player(client, admin_headers, "全链路玩家")["id"]
    dep = client.post(
        f"/api/v1/players/{player_id}/deposits",
        json={"amount_cents": 2000, "note": "充值"},
        headers=admin_headers,
    ).json()["entry"]["id"]
    sess_id = create_session(client, admin_headers, [player_id], tea=300)["id"]
    today = now_text()[:10]
    stamp = now_text()

    with dbmod.write_session() as db:
        u = db.get(User, admin["id"])
        assert u is not None
        u.salary_player_id = player_id
        cf = ChannelFinanceEntry(
            merchant_id=admin["merchant_id"],
            kind="expense",
            reason="签到奖励测试",
            amount_cents=100,
            occurred_on=today,
            source="manual",
            recorder_id=admin["id"],
            created_at=stamp,
            updated_at=stamp,
        )
        db.add(cf)
        db.flush()
        db.add(
            CheckinReward(
                merchant_id=admin["merchant_id"],
                player_id=player_id,
                cycle_start_date=today,
                milestone_days=1,
                reward_cents=100,
                achieved_on=today,
                trigger_session_id=sess_id,
                ledger_entry_id=dep,
                channel_entry_id=cf.id,
                operator_id=admin["id"],
                created_at=stamp,
            )
        )
        db.add(
            CheckinManualDay(
                merchant_id=admin["merchant_id"],
                player_id=player_id,
                checked_on=today,
                note="补卡",
                operator_id=admin["id"],
                created_at=stamp,
            )
        )
        db.add(
            SalaryPayment(
                merchant_id=admin["merchant_id"],
                user_id=admin["id"],
                player_id=player_id,
                wage_date=today,
                period_start=stamp,
                period_end=stamp,
                amount_cents=100,
                batch_id="batch-test",
                pay_method="deposit",
                ledger_entry_id=dep,
                paid_by=admin["id"],
                created_at=stamp,
            )
        )
        db.add(
            HonorReaction(
                merchant_id=admin["merchant_id"],
                target_player_id=player_id,
                actor_player_id=player_id,
                reaction_type="worship",
                reacted_on=today,
                created_at=stamp,
            )
        )
        grp = PlayerGroup(
            merchant_id=admin["merchant_id"],
            owner_user_id=admin["id"],
            name="测试组",
            sort_order=0,
            created_at=stamp,
            updated_at=stamp,
        )
        db.add(grp)
        db.flush()
        db.add(PlayerGroupMember(group_id=grp.id, player_id=player_id, created_at=stamp))

    # 创建并归档删除一个有关联的账号，校验 merchant_row user_count 与 _user_or_404 均排除它
    from tests.conftest import DEFAULT_PASSWORD

    tmp_user = client.post(
        "/api/v1/users",
        json={"username": "gone_user", "password": DEFAULT_PASSWORD, "display_name": "已删", "role": "staff"},
        headers=admin_headers,
    ).json()
    with dbmod.write_session() as db:
        db.add(
            LedgerEntry(
                merchant_id=admin["merchant_id"],
                player_id=player_id,
                reason="add_deposit",
                amount_cents=100,
                bonus_amount_cents=0,
                balance_before_cents=1700,
                balance_after_cents=1800,
                deposit_after_cents=1800,
                bonus_after_cents=0,
                operator_id=tmp_user["id"],
                created_at=stamp,
            )
        )
    assert client.patch(f"/api/v1/users/{tmp_user['id']}", json={"is_active": False}, headers=admin_headers).status_code == 200
    assert client.delete(f"/api/v1/users/{tmp_user['id']}", headers=admin_headers).json()["mode"] == "archived"

    merchants = client.get("/api/v1/platform/merchants", headers=superadmin_headers).json()
    m1 = next(m for m in merchants if m["id"] == admin["merchant_id"])
    assert m1["user_count"] == 1
    assert (
        client.patch(
            f"/api/v1/platform/users/{tmp_user['id']}",
            json={"is_active": True},
            headers=superadmin_headers,
        ).status_code
        == 404
    )

    res = _purge(client, superadmin_headers, admin["merchant_id"], "默认商家", note="全链路清空")
    assert res.status_code == 200, res.text
    with dbmod.read_session() as db:
        assert db.scalar(select(func.count()).select_from(CheckinReward)) == 0
        assert db.scalar(select(func.count()).select_from(CheckinManualDay)) == 0
        assert db.scalar(select(func.count()).select_from(SalaryPayment)) == 0
        assert db.scalar(select(func.count()).select_from(HonorReaction)) == 0
        assert db.scalar(select(func.count()).select_from(PlayerGroup)) == 0
        u = db.get(User, admin["id"])
        assert u is not None and u.salary_player_id is None


def test_purge_writes_audit_and_backup(
    client, superadmin_headers, admin_headers, admin, database
) -> None:
    _seed_shop(client, admin_headers, admin["id"])
    assert _purge(client, superadmin_headers, 1, "默认商家").status_code == 200

    import sqlite3

    conn = sqlite3.connect(database)
    try:
        row = conn.execute(
            "SELECT action, detail, ip FROM audit_logs WHERE action='purge_merchant_data'"
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    assert "默认商家" in row[1]
    assert "pre-purge-1-" in row[1]
    assert row[2]  # 记录真实 IP

    backups = list(database.parent.glob("backups/pre-purge-1-*.db"))
    assert len(backups) == 1


def test_purge_rejects_platform_merchant(client, superadmin_headers, superadmin) -> None:
    platform_id = superadmin["merchant_id"]
    assert (
        client.get(
            f"/api/v1/platform/merchants/{platform_id}/purge-preview",
            headers=superadmin_headers,
        ).status_code
        == 404
    )
    assert _purge(client, superadmin_headers, platform_id, "平台管理").status_code == 404


def test_new_merchant_has_empty_tool_lists(client, superadmin_headers) -> None:
    _new_merchant(
        client,
        superadmin_headers,
        name="空白名单店",
        admin_username="blank-boss",
    )
    login = _login(client, "blank-boss")
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    payload = client.get("/api/v1/tools/name-lists", headers=headers).json()
    assert payload == {"lists": []}


def test_hide_in_dashboard_excludes_from_operator_summary_only(
    client, superadmin_headers, admin_headers
) -> None:
    """开启 hide_in_dashboard 的账号仅在看板「时段操作人汇总」及发工资名单中隐藏，段位维护/今日实时/流水不变。"""
    # 为默认商家创建发工资专用账号
    created = client.post(
        "/api/v1/platform/merchants/1/users",
        json={
            "username": "gz_hidden",
            "password": DEFAULT_PASSWORD,
            "display_name": "发工资",
            "role": "admin",
        },
        headers=superadmin_headers,
    )
    assert created.status_code == 201, created.text
    gz_id = created.json()["id"]
    assert created.json()["hide_in_dashboard"] is False

    # 门店管理员无权操作平台账号开关
    assert (
        client.patch(
            f"/api/v1/platform/users/{gz_id}",
            json={"hide_in_dashboard": True},
            headers=admin_headers,
        ).status_code
        == 403
    )

    # 开发者开启汇总隐藏
    toggled = client.patch(
        f"/api/v1/platform/users/{gz_id}",
        json={"can_pay_salary": True, "hide_in_dashboard": True},
        headers=superadmin_headers,
    )
    assert toggled.status_code == 200, toggled.text
    assert toggled.json()["hide_in_dashboard"] is True

    gz_tok = _login(client, "gz_hidden").json()["access_token"]
    gz_headers = {"Authorization": f"Bearer {gz_tok}"}

    # 用 gz_hidden 新建玩家（带段位位置）、加押金 3000 分、开局扣茶水 200 分
    p = new_player(client, gz_headers, "隐身统计测试#0001", account="翡翠·打野")
    assert (
        client.post(
            f"/api/v1/players/{p['id']}/deposits",
            json={"amount_cents": 3000, "note": "手动测试押金"},
            headers=gz_headers,
        ).status_code
        == 201
    )
    create_session(client, gz_headers, [p["id"]], tea=200)

    # 1. 时段操作人汇总与发工资预览中完全隐藏 gz_hidden（rows 与 totals 均排除）
    sm = client.get("/api/v1/summary/operators", headers=admin_headers).json()
    assert gz_id not in {row["user"]["id"] for row in sm["rows"]}
    assert sm["totals"]["add_deposit_cents"] == 0
    assert sm["totals"]["tea_cents"] == 0

    sal_prev = client.get(
        "/api/v1/salary/preview",
        params={"date_from": sm["date_from"], "date_to": sm["date_to"]},
        headers=gz_headers,
    ).json()
    assert gz_id not in {row["user_id"] for row in sal_prev["items"]}

    # 2. 段位位置维护统计、今日实时与账本流水仍保留该账号
    maint = client.get("/api/v1/summary/account-maintenance", headers=admin_headers).json()
    assert gz_id in {row["user"]["id"] for row in maint["rows"]}

    ov = client.get("/api/v1/overview", headers=admin_headers).json()
    assert ov["today"]["tea_cents"] == 200
    assert ov["today"]["add_deposit_cents"] == 3000

    # 3. 关闭汇总隐藏后立即恢复显示
    assert (
        client.patch(
            f"/api/v1/platform/users/{gz_id}",
            json={"hide_in_dashboard": False},
            headers=superadmin_headers,
        ).status_code
        == 200
    )
    sm2 = client.get("/api/v1/summary/operators", headers=admin_headers).json()
    assert gz_id in {row["user"]["id"] for row in sm2["rows"]}
    assert sm2["totals"]["add_deposit_cents"] == 3000
    assert sm2["totals"]["tea_cents"] == 200

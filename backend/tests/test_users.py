"""账号管理的权限与约束。"""

from __future__ import annotations

from tests.conftest import DEFAULT_PASSWORD


def test_staff_cannot_create_user(client, staff_headers) -> None:
    response = client.post(
        "/api/v1/users",
        json={"username": "newbie", "password": DEFAULT_PASSWORD, "role": "staff"},
        headers=staff_headers,
    )
    assert response.status_code == 403


def test_admin_creates_staff(client, admin_headers) -> None:
    response = client.post(
        "/api/v1/users",
        json={
            "username": "XiaoMei",
            "password": DEFAULT_PASSWORD,
            "display_name": "小美",
            "role": "staff",
        },
        headers=admin_headers,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["username"] == "xiaomei"
    assert body["role"] == "staff"
    assert body["display_name"] == "小美"

    listed = client.get("/api/v1/users", headers=admin_headers).json()
    assert {item["username"] for item in listed} >= {"xiaomei"}


def test_duplicate_username_rejected(client, admin_headers) -> None:
    payload = {"username": "sameone", "password": DEFAULT_PASSWORD, "role": "staff"}
    assert client.post("/api/v1/users", json=payload, headers=admin_headers).status_code == 201
    again = client.post("/api/v1/users", json=payload, headers=admin_headers)
    assert again.status_code == 400
    assert "已存在" in again.json()["detail"]


def test_invalid_username_rejected(client, admin_headers) -> None:
    response = client.post(
        "/api/v1/users",
        json={"username": "中文名", "password": DEFAULT_PASSWORD, "role": "staff"},
        headers=admin_headers,
    )
    assert response.status_code == 400


def test_admin_cannot_disable_self(client, admin_headers, admin) -> None:
    response = client.patch(
        f"/api/v1/users/{admin['id']}",
        json={"is_active": False},
        headers=admin_headers,
    )
    assert response.status_code == 400
    assert "自己" in response.json()["detail"]


def test_last_admin_cannot_be_demoted(client, admin_headers, admin) -> None:
    response = client.patch(
        f"/api/v1/users/{admin['id']}",
        json={"role": "staff"},
        headers=admin_headers,
    )
    assert response.status_code == 400


def test_reset_password_invalidates_token(client, admin_headers, staff) -> None:
    response = client.post(
        f"/api/v1/users/{staff['id']}/password",
        json={"new_password": "ResetPass123"},
        headers=admin_headers,
    )
    assert response.status_code == 204
    me = client.get("/api/v1/auth/me", headers=staff["headers"])
    assert me.status_code == 401

    login = client.post(
        "/api/v1/auth/login",
        json={"username": staff["username"], "password": "ResetPass123"},
    )
    assert login.status_code == 200


def test_staff_cannot_list_users(client, staff_headers) -> None:
    assert client.get("/api/v1/users", headers=staff_headers).status_code == 403


def test_admin_manages_per_user_dividend_rate(client, admin_headers, admin, staff) -> None:
    # 创建带自定义分红比例的新员工
    created = client.post(
        "/api/v1/users",
        json={
            "username": "rate_staff",
            "password": DEFAULT_PASSWORD,
            "display_name": "高比例店员",
            "role": "staff",
            "dividend_rate_percent": 65,
        },
        headers=admin_headers,
    )
    assert created.status_code == 201
    assert created.json()["dividend_rate_percent"] == 65

    # 修改已有店员与管理员自己的分红比例
    upd_staff = client.patch(
        f"/api/v1/users/{staff['id']}",
        json={"dividend_rate_percent": 35},
        headers=admin_headers,
    )
    assert upd_staff.status_code == 200
    assert upd_staff.json()["dividend_rate_percent"] == 35

    upd_admin = client.patch(
        f"/api/v1/users/{admin['id']}",
        json={"dividend_rate_percent": 70},
        headers=admin_headers,
    )
    assert upd_admin.status_code == 200
    assert upd_admin.json()["dividend_rate_percent"] == 70

    # 修改 display_name 时不传 dividend_rate_percent，不能把已设置的专属比例清掉
    rename_only = client.patch(
        f"/api/v1/users/{staff['id']}",
        json={"display_name": "改名不掉比例"},
        headers=admin_headers,
    )
    assert rename_only.status_code == 200
    assert rename_only.json()["display_name"] == "改名不掉比例"
    assert rename_only.json()["dividend_rate_percent"] == 35

    # 显式传 null 恢复跟随全店默认
    reset_rate = client.patch(
        f"/api/v1/users/{staff['id']}",
        json={"dividend_rate_percent": None},
        headers=admin_headers,
    )
    assert reset_rate.status_code == 200
    assert reset_rate.json()["dividend_rate_percent"] is None

    # 非法范围（<0 或 >100）被拦截
    assert (
        client.patch(
            f"/api/v1/users/{staff['id']}",
            json={"dividend_rate_percent": 101},
            headers=admin_headers,
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/users/{staff['id']}",
            json={"dividend_rate_percent": -1},
            headers=admin_headers,
        ).status_code
        == 422
    )

    # 列表返回每个账号的分红比例字段
    listed = {row["id"]: row for row in client.get("/api/v1/users", headers=admin_headers).json()}
    assert listed[admin["id"]]["dividend_rate_percent"] == 70
    assert listed[staff["id"]]["dividend_rate_percent"] is None
    assert listed[created.json()["id"]]["dividend_rate_percent"] == 65


def test_disabled_accounts_sorted_after_active(
    client, superadmin_headers, admin_headers, admin, staff
) -> None:
    s1 = client.post(
        "/api/v1/users",
        json={"username": "sort_s1", "password": DEFAULT_PASSWORD, "role": "staff"},
        headers=admin_headers,
    ).json()
    s2 = client.post(
        "/api/v1/users",
        json={"username": "sort_s2", "password": DEFAULT_PASSWORD, "role": "staff"},
        headers=admin_headers,
    ).json()

    # 停用 id 较小的 staff 与 s1，保留 admin 和 s2 启用
    assert (
        client.patch(
            f"/api/v1/users/{staff['id']}",
            json={"is_active": False},
            headers=admin_headers,
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/users/{s1['id']}",
            json={"is_active": False},
            headers=admin_headers,
        ).status_code
        == 200
    )

    expected = [admin["id"], s2["id"], staff["id"], s1["id"]]
    assert [u["id"] for u in client.get("/api/v1/users", headers=admin_headers).json()] == expected
    assert [
        u["id"] for u in client.get("/api/v1/records/operators", headers=admin_headers).json()
    ] == expected
    assert [
        u["id"]
        for u in client.get(
            f"/api/v1/platform/merchants/{admin['merchant_id']}/users",
            headers=superadmin_headers,
        ).json()
    ] == expected

    # 重新启用 staff 后，按启用组内 id 升序回到 s2 之前，s1 仍在最后
    assert (
        client.patch(
            f"/api/v1/users/{staff['id']}",
            json={"is_active": True},
            headers=admin_headers,
        ).status_code
        == 200
    )
    expected_re_enabled = [admin["id"], staff["id"], s2["id"], s1["id"]]
    assert [u["id"] for u in client.get("/api/v1/users", headers=admin_headers).json()] == expected_re_enabled
    assert [
        u["id"] for u in client.get("/api/v1/records/operators", headers=admin_headers).json()
    ] == expected_re_enabled
    assert [
        u["id"]
        for u in client.get(
            f"/api/v1/platform/merchants/{admin['merchant_id']}/users",
            headers=superadmin_headers,
        ).json()
    ] == expected_re_enabled


def test_delete_inactive_user_physical_and_archive(
    client, admin_headers, staff_headers, admin, staff
) -> None:
    # 店员不可删除账号
    assert client.delete(f"/api/v1/users/{staff['id']}", headers=staff_headers).status_code == 403
    # 不能删自己
    assert client.delete(f"/api/v1/users/{admin['id']}", headers=admin_headers).status_code == 400
    # 启用中的账号不能删，必须先停用
    assert client.delete(f"/api/v1/users/{staff['id']}", headers=admin_headers).status_code == 400

    # 1) 零历史引用账号：物理删除
    fresh = client.post(
        "/api/v1/users",
        json={"username": "temp_idle", "password": DEFAULT_PASSWORD, "display_name": "闲置号", "role": "staff"},
        headers=admin_headers,
    )
    assert fresh.status_code == 201
    fresh_id = fresh.json()["id"]
    assert (
        client.patch(f"/api/v1/users/{fresh_id}", json={"is_active": False}, headers=admin_headers).status_code
        == 200
    )
    del_res = client.delete(f"/api/v1/users/{fresh_id}", headers=admin_headers)
    assert del_res.status_code == 200
    assert del_res.json()["mode"] == "deleted"
    assert fresh_id not in [u["id"] for u in client.get("/api/v1/users", headers=admin_headers).json()]

    # 2) 有历史业务引用的账号：归档隐藏并保留历史记录
    from tests.test_players import new_player

    p = new_player(client, staff_headers, "历史关联玩家")
    assert (
        client.patch(
            f"/api/v1/users/{staff['id']}", json={"is_active": False}, headers=admin_headers
        ).status_code
        == 200
    )
    arch_res = client.delete(f"/api/v1/users/{staff['id']}", headers=admin_headers)
    assert arch_res.status_code == 200
    assert arch_res.json()["mode"] == "archived"

    # 不再出现在账号管理列表，也不能再登录或重复删除
    assert staff["id"] not in [u["id"] for u in client.get("/api/v1/users", headers=admin_headers).json()]
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"username": staff["username"], "password": DEFAULT_PASSWORD},
        ).status_code
        == 401
    )
    assert client.delete(f"/api/v1/users/{staff['id']}", headers=admin_headers).status_code == 404

    # 历史玩家创建人仍正常显示原操作人姓名
    player_row = client.get(f"/api/v1/players/{p['id']}", headers=admin_headers).json()
    assert player_row["creator"]["id"] == staff["id"]
    assert player_row["creator"]["display_name"]

    # 归档删除后原用户名释放，本店可重建同名账号且可正常登录
    recreated = client.post(
        "/api/v1/users",
        json={
            "username": staff["username"],
            "password": "NewStaffPass123",
            "display_name": "新同名店员",
            "role": "staff",
        },
        headers=admin_headers,
    )
    assert recreated.status_code == 201, recreated.text
    assert recreated.json()["id"] != staff["id"]
    relogin = client.post(
        "/api/v1/auth/login",
        json={"username": staff["username"], "password": "NewStaffPass123"},
    )
    assert relogin.status_code == 200
    assert relogin.json()["user"]["id"] == recreated.json()["id"]


def test_legacy_custodian_admin_can_be_disabled_and_deleted(
    client, superadmin_headers, admin_headers, admin
) -> None:
    """历史库中曾写入 merchants.custodian_user_id 的首任管理员，在另有启用管理员时允许停用和删除。"""
    from app import db as dbmod
    from app.models import Merchant

    with dbmod.write_session() as session:
        merchant = session.get(Merchant, admin["merchant_id"])
        assert merchant is not None
        merchant.custodian_user_id = admin["id"]

    # 创建第二个管理员用于接管操作
    second = client.post(
        "/api/v1/users",
        json={"username": "admin_two", "password": DEFAULT_PASSWORD, "display_name": "二号管理", "role": "admin"},
        headers=admin_headers,
    )
    assert second.status_code == 201
    second_login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin_two", "password": DEFAULT_PASSWORD},
    )
    assert second_login.status_code == 200
    second_headers = {"Authorization": f"Bearer {second_login.json()['access_token']}"}

    # 开发者和门店管理员均不再被「保管现金，先交班」拦截
    disabled = client.patch(
        f"/api/v1/platform/users/{admin['id']}",
        json={"is_active": False},
        headers=superadmin_headers,
    )
    assert disabled.status_code == 200
    assert disabled.json()["is_active"] is False

    deleted = client.delete(f"/api/v1/users/{admin['id']}", headers=second_headers)
    assert deleted.status_code == 200
    assert deleted.json()["mode"] in ("deleted", "archived")

    # 最后一个启用管理员仍受保护，不可停用
    last_disable = client.patch(
        f"/api/v1/platform/users/{second.json()['id']}",
        json={"is_active": False},
        headers=superadmin_headers,
    )
    assert last_disable.status_code == 400
    assert "最后一个启用的管理员" in last_disable.json()["detail"]

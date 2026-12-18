"""权限矩阵。"""

from __future__ import annotations

from tests.test_players import add_money, new_player


def test_unauthenticated_calls_are_401(client) -> None:
    checks = [
        ("get", "/api/v1/players"),
        ("get", "/api/v1/summary/operators"),
        ("get", "/api/v1/queue"),
        ("get", "/api/v1/records/deposits"),
        ("get", "/api/v1/overview"),
        ("post", "/api/v1/sessions"),
        ("post", "/api/v1/transfers"),
    ]
    for method, path in checks:
        if method == "post":
            response = client.post(path, json={})
        else:
            response = client.get(path)
        assert response.status_code in (401, 422), (method, path, response.status_code)


def test_staff_can_do_money_operations(client, admin_headers, staff_headers) -> None:
    player = new_player(client, admin_headers, "店员能操作")
    pid = player["id"]
    assert client.post(
        f"/api/v1/players/{pid}/deposits",
        json={"amount_cents": 1000},
        headers=staff_headers,
    ).status_code == 201
    assert client.post(
        f"/api/v1/players/{pid}/refunds",
        json={"amount_cents": 200},
        headers=staff_headers,
    ).status_code == 201
    other = new_player(client, admin_headers, "店员划转目标")
    assert client.post(
        "/api/v1/transfers",
        json={"from_player_id": pid, "to_player_id": other["id"], "amount_cents": 100},
        headers=staff_headers,
    ).status_code == 201


def test_staff_can_create_and_edit_player(client, staff_headers) -> None:
    created = client.post(
        "/api/v1/players", json={"game_id": "店员建的"}, headers=staff_headers
    )
    assert created.status_code == 201
    pid = created.json()["id"]
    assert client.patch(
        f"/api/v1/players/{pid}", json={"remark": "改备注"}, headers=staff_headers
    ).status_code == 200


def test_staff_cannot_change_settings(client, staff_headers) -> None:
    response = client.patch(
        "/api/v1/settings", json={"last_tea_cents": 999}, headers=staff_headers
    )
    assert response.status_code == 403


def test_staff_cannot_reconcile(client, staff_headers) -> None:
    assert client.get("/api/v1/reconcile", headers=staff_headers).status_code == 403


def test_staff_can_read_settings(client, staff_headers) -> None:
    response = client.get("/api/v1/settings", headers=staff_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["last_tea_cents"] == 200
    # 店员读取设置时不得暴露任何分红模式/比例字段
    assert "dividend_mode" not in body
    assert "dividend_rate_percent" not in body
    assert "dividend_fixed_cents" not in body


def test_admin_can_read_dividend_settings(client, admin_headers) -> None:
    body = client.get("/api/v1/settings", headers=admin_headers).json()
    assert body["dividend_mode"] == "percent"
    assert body["dividend_rate_percent"] == 50
    assert body["dividend_fixed_cents"] == 0


def test_overview_hides_dividend_and_operator_details_from_staff(
    client, admin_headers, staff_headers, staff
) -> None:
    player = new_player(client, admin_headers, "总览隔离客")
    client.post(
        "/api/v1/sessions",
        json={"player_ids": [player["id"]], "tea_fee_cents": 400},
        headers=staff_headers,
    )

    admin_ov = client.get("/api/v1/overview", headers=admin_headers).json()
    assert admin_ov["dividend_rate_percent"] == 50
    assert len(admin_ov["today_operators"]) >= 1
    assert "dividend_cents" in admin_ov["today"]

    staff_ov = client.get("/api/v1/overview", headers=staff_headers).json()
    assert staff_ov["today_operators"] == []
    assert "dividend_mode" not in staff_ov
    assert "dividend_rate_percent" not in staff_ov
    assert "dividend_fixed_cents" not in staff_ov
    assert "dividend_cents" not in staff_ov["today"]
    assert staff_ov["today"]["tea_cents"] == 400


def test_admin_can_update_settings(client, admin_headers) -> None:
    response = client.patch(
        "/api/v1/settings",
        json={"last_tea_cents": 300, "deposit_low_cents": 2000, "deposit_high_cents": 5000},
        headers=admin_headers,
    )
    assert response.status_code == 200
    assert response.json()["last_tea_cents"] == 300
    assert response.json()["deposit_low_cents"] == 2000


def test_settings_reject_bad_thresholds(client, admin_headers) -> None:
    response = client.patch(
        "/api/v1/settings",
        json={"deposit_low_cents": 6000, "deposit_high_cents": 3000},
        headers=admin_headers,
    )
    assert response.status_code == 400
    assert "上限" in response.json()["detail"]


def test_admin_reconcile_ok(client, admin_headers) -> None:
    player = new_player(client, admin_headers, "对账哥")
    add_money(client, admin_headers, player["id"], 500)
    body = client.get("/api/v1/reconcile", headers=admin_headers).json()
    assert body["ok"] is True
    assert body["problems"] == []


def test_website_url_settings_and_overview(
    client, admin_headers, staff_headers, admin_b_headers
) -> None:
    # 默认门店留空
    assert client.get("/api/v1/settings", headers=staff_headers).json()["website_url"] == ""
    assert client.get("/api/v1/overview", headers=staff_headers).json()["website_url"] == ""

    # 店员不能修改
    assert (
        client.patch(
            "/api/v1/settings",
            json={"website_url": "https://jg.mwdec25.cn/"},
            headers=staff_headers,
        ).status_code
        == 403
    )

    # 非 http/https 协议被拒绝
    bad = client.patch(
        "/api/v1/settings",
        json={"website_url": "javascript:alert(1)"},
        headers=admin_headers,
    )
    assert bad.status_code == 400

    # 管理员设置后，店员的 /settings 与 /overview 均可同步读到，且与他店隔离
    ok = client.patch(
        "/api/v1/settings",
        json={"website_url": " https://jg.mwdec25.cn/ "},
        headers=admin_headers,
    )
    assert ok.status_code == 200
    assert ok.json()["website_url"] == "https://jg.mwdec25.cn/"
    assert (
        client.get("/api/v1/overview", headers=staff_headers).json()["website_url"]
        == "https://jg.mwdec25.cn/"
    )
    assert client.get("/api/v1/overview", headers=admin_b_headers).json()["website_url"] == ""

    # 管理员清空后恢复隐藏
    cleared = client.patch(
        "/api/v1/settings",
        json={"website_url": "   "},
        headers=admin_headers,
    )
    assert cleared.status_code == 200
    assert cleared.json()["website_url"] == ""
    assert client.get("/api/v1/overview", headers=staff_headers).json()["website_url"] == ""

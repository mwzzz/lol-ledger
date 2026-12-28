"""操作人分红汇总：分钟级区间、个人分红比例与店员端脱敏。

注：旧版 /api/v1/reports/dividends/* 结算接口已于 2026-12-28 下线（由看板「发工资」替代），
历史结算表 dividend_settlements / dividend_settlement_sessions 保留只读存档。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tests.test_players import add_money, new_player
from tests.test_sessions import create_session

CN = timezone(timedelta(hours=8))
TODAY = datetime.now(CN).date().isoformat()


def test_retired_dividend_settlement_endpoints_return_404(client, admin_headers) -> None:
    assert client.get("/api/v1/reports/dividends/preview", headers=admin_headers).status_code == 404
    assert client.get("/api/v1/reports/dividends/settlements", headers=admin_headers).status_code == 404
    assert (
        client.post(
            "/api/v1/reports/dividends/settle",
            json={"user_ids": [1]},
            headers=admin_headers,
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/reports/dividends/settlements/1/void",
            json={"note": "test"},
            headers=admin_headers,
        ).status_code
        == 404
    )


def test_summary_supports_minutes(client, admin_headers, admin) -> None:
    """汇总接口同样吃分钟级区间。"""
    player = new_player(client, admin_headers, "分钟客")
    add_money(client, admin_headers, player["id"], 2000)
    create_session(
        client, admin_headers, [player["id"]], tea=400, played_at=f"{TODAY}T14:20:00"
    )

    inside = client.get(
        "/api/v1/summary/operators",
        params={"date_from": f"{TODAY}T14:00", "date_to": f"{TODAY}T14:30"},
        headers=admin_headers,
    ).json()
    assert inside["totals"]["session_count"] == 1
    assert inside["totals"]["tea_cents"] == 400

    outside = client.get(
        "/api/v1/summary/operators",
        params={"date_from": f"{TODAY}T15:00", "date_to": f"{TODAY}T16:00"},
        headers=admin_headers,
    ).json()
    assert outside["totals"]["session_count"] == 0


def test_per_user_dividend_rates_and_staff_isolation(
    client, admin_headers, admin, staff
) -> None:
    """管理员可设个人分红比例；看板汇总按各人比例结算，店员只见自己且不知他人与全店默认。"""
    from tests.conftest import DEFAULT_PASSWORD

    staff_b = client.post(
        "/api/v1/users",
        json={
            "username": "staff_b_rate",
            "password": DEFAULT_PASSWORD,
            "display_name": "默认比例店员",
            "role": "staff",
        },
        headers=admin_headers,
    ).json()
    staff_b_headers = {
        "Authorization": f"Bearer {client.post('/api/v1/auth/login', json={'username': 'staff_b_rate', 'password': DEFAULT_PASSWORD}).json()['access_token']}"
    }

    client.patch(
        f"/api/v1/users/{staff['id']}",
        json={"dividend_rate_percent": 30},
        headers=admin_headers,
    )
    client.patch(
        f"/api/v1/users/{admin['id']}",
        json={"dividend_rate_percent": 60},
        headers=admin_headers,
    )

    p1 = new_player(client, admin_headers, "个人分红客1")
    p2 = new_player(client, admin_headers, "个人分红客2")
    # admin 开 1 局 2 人 * 500 = 1000 茶水 -> 60% = 600
    create_session(client, admin_headers, [p1["id"], p2["id"]], tea=500)
    # staff 开 1 局 2 人 * 500 = 1000 茶水 -> 30% = 300
    create_session(client, staff["headers"], [p1["id"], p2["id"]], tea=500)
    # staff_b 开 1 局 2 人 * 500 = 1000 茶水 -> 默认 50% = 500
    create_session(client, staff_b_headers, [p1["id"], p2["id"]], tea=500)

    # 管理员看全部 3 人、全店默认 50% 与各人自定义/默认标记
    admin_sum = client.get("/api/v1/summary/operators", headers=admin_headers).json()
    assert admin_sum["dividend_rate_percent"] == 50
    by_id = {row["user"]["id"]: row for row in admin_sum["rows"]}
    assert set(by_id) == {admin["id"], staff["id"], staff_b["id"]}
    assert by_id[admin["id"]]["dividend_cents"] == 600
    assert by_id[admin["id"]]["dividend_rate_percent"] == 60
    assert by_id[admin["id"]]["dividend_rate_custom"] is True
    assert by_id[staff["id"]]["dividend_cents"] == 300
    assert by_id[staff["id"]]["dividend_rate_percent"] == 30
    assert by_id[staff["id"]]["dividend_rate_custom"] is True
    assert by_id[staff_b["id"]]["dividend_cents"] == 500
    assert by_id[staff_b["id"]]["dividend_rate_percent"] == 50
    assert by_id[staff_b["id"]]["dividend_rate_custom"] is False
    assert admin_sum["totals"]["dividend_cents"] == 1400

    # 店员调 summary/operators（含 actual=true）：只见自己一行、只见分红金额，不透出分红比例/模式/自定义标记
    for url in ("/api/v1/summary/operators", "/api/v1/summary/operators?actual=true"):
        staff_sum = client.get(url, headers=staff["headers"]).json()
        assert len(staff_sum["rows"]) == 1
        only_row = staff_sum["rows"][0]
        assert only_row["user"]["id"] == staff["id"]
        assert only_row["dividend_cents"] == 300
        assert "dividend_rate_percent" not in only_row
        assert "dividend_rate_custom" not in only_row
        assert "dividend_rate_percent" not in staff_sum
        assert "dividend_mode" not in staff_sum
        assert "dividend_fixed_cents" not in staff_sum
        assert staff_sum["totals"]["dividend_cents"] == 300
        assert staff_sum["totals"]["tea_cents"] == 1000

    # 切回每局固定模式后，统一按每局固定金额计算
    client.patch(
        "/api/v1/settings",
        json={"dividend_mode": "fixed", "dividend_fixed_cents": 400},
        headers=admin_headers,
    )
    fixed_sum = client.get("/api/v1/summary/operators", headers=admin_headers).json()
    fixed_by_id = {row["user"]["id"]: row["dividend_cents"] for row in fixed_sum["rows"]}
    assert fixed_by_id == {admin["id"]: 400, staff["id"]: 400, staff_b["id"]: 400}

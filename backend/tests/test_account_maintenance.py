"""玩家段位位置维护追踪、缺段位位置筛选、看板维护统计与商家隔离。"""

from __future__ import annotations

from datetime import date, timedelta

from tests.conftest import create_merchant_direct, create_user_direct
from tests.test_players import new_player


def test_missing_account_filter_and_maintainer_tracking(
    client, admin_headers, staff_headers
) -> None:
    admin2 = create_user_direct("admin2", role="admin", display_name="二店长")
    h2 = admin2["headers"]

    # 创建：p1 带段位、p2 不带段位、p3 空白段位
    p1 = new_player(client, admin_headers, "有段位#1001", account="钻石打野")
    p2 = new_player(client, staff_headers, "缺段位#1002", account="")
    p3 = new_player(client, admin_headers, "空格段位#1003", account="   ")

    # missing_account=true 只筛出 p2 / p3
    r_missing = client.get(
        "/api/v1/players",
        params={"missing_account": True},
        headers=staff_headers,
    )
    assert r_missing.status_code == 200
    missing_ids = {item["id"] for item in r_missing.json()["items"]}
    assert missing_ids == {p2["id"], p3["id"]}

    # missing_account=false 只筛出 p1
    r_filled = client.get(
        "/api/v1/players",
        params={"missing_account": False},
        headers=staff_headers,
    )
    assert r_filled.status_code == 200
    assert {item["id"] for item in r_filled.json()["items"]} == {p1["id"]}

    # 改 p1 备注/签到但不动段位，不应覆盖原维护人
    assert (
        client.patch(
            f"/api/v1/players/{p1['id']}",
            json={"remark": "常来", "checkin_enrolled": True},
            headers=h2,
        ).status_code
        == 200
    )

    # 二店长补齐 p2 段位位置 -> 维护人记为 admin2
    assert (
        client.patch(
            f"/api/v1/players/{p2['id']}",
            json={"account": "翡翠中辅"},
            headers=h2,
        ).status_code
        == 200
    )

    today = date.today().isoformat()
    sm_admin = client.get(
        f"/api/v1/summary/account-maintenance?date_from={today}&date_to={today}",
        headers=admin_headers,
    )
    assert sm_admin.status_code == 200, sm_admin.text
    data = sm_admin.json()
    assert data["total_players"] == 3
    assert data["filled_count"] == 2
    assert data["missing_count"] == 1
    assert data["period_filled_count"] == 2
    by_username = {r["user"]["username"]: r for r in data["rows"]}
    assert by_username["admin"]["total_count"] == 1
    assert by_username["admin"]["user"]["role"] == "admin"
    assert by_username["admin2"]["total_count"] == 1
    assert by_username["admin2"]["period_count"] == 1

    # 清空 p1 的段位位置 -> 仅剩 admin2 维护 1 人，待补回到 2 人
    assert (
        client.patch(
            f"/api/v1/players/{p1['id']}",
            json={"account": ""},
            headers=admin_headers,
        ).status_code
        == 200
    )
    sm_after_clear = client.get(
        f"/api/v1/summary/account-maintenance?date_from={today}&date_to={today}",
        headers=admin_headers,
    ).json()
    assert sm_after_clear["filled_count"] == 1
    assert sm_after_clear["missing_count"] == 2
    assert len(sm_after_clear["rows"]) == 1
    assert sm_after_clear["rows"][0]["user"]["username"] == "admin2"

    # 店员查看只能看到自己维护的数量（本例中为 0 人），不能看其他人的
    sm_staff = client.get(
        f"/api/v1/summary/account-maintenance?date_from={today}&date_to={today}",
        headers=staff_headers,
    ).json()
    assert sm_staff["filled_count"] == 1
    assert sm_staff["missing_count"] == 2
    assert sm_staff["rows"] == []

    # 选历史时段时 period_count 应为 0，total_count 仍保持 1
    yesterday = (date.today() - timedelta(days=2)).isoformat()
    sm_old = client.get(
        f"/api/v1/summary/account-maintenance?date_from={yesterday}&date_to={yesterday}",
        headers=admin_headers,
    ).json()
    assert sm_old["period_filled_count"] == 0
    assert sm_old["rows"][0]["total_count"] == 1
    assert sm_old["rows"][0]["period_count"] == 0

    # 商家隔离：另一家门店完全独立
    m2 = create_merchant_direct("分店二")
    u2 = create_user_direct("m2boss", role="admin", merchant_id=m2)
    sm_m2 = client.get(
        "/api/v1/summary/account-maintenance",
        headers=u2["headers"],
    ).json()
    assert sm_m2["total_players"] == 0
    assert sm_m2["filled_count"] == 0
    assert sm_m2["rows"] == []

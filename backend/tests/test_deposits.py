"""押金规则：加、退、划，以及事务回滚与余额恒等式。"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app import db as dbmod
from tests.test_players import add_money, new_player
from tests.test_sessions import create_session


def balance(client, headers, player_id: int) -> int:
    return client.get(f"/api/v1/players/{player_id}", headers=headers).json()["deposit_cents"]


def test_add_deposit_positive_only(client, admin_headers) -> None:
    player = new_player(client, admin_headers, "加钱哥")
    for amount in (0, -100):
        response = client.post(
            f"/api/v1/players/{player['id']}/deposits",
            json={"amount_cents": amount},
            headers=admin_headers,
        )
        assert response.status_code == 400
        assert "大于 0" in response.json()["detail"]


def test_add_deposit_writes_entry_and_balance(client, admin_headers) -> None:
    player = new_player(client, admin_headers, "加钱姐")
    body = client.post(
        f"/api/v1/players/{player['id']}/deposits",
        json={"amount_cents": 1000, "note": "微信"},
        headers=admin_headers,
    ).json()
    assert body["entry"]["reason"] == "add_deposit"
    assert body["entry"]["balance_before_cents"] == 0
    assert body["entry"]["balance_after_cents"] == 1000
    assert body["entry"]["signed_amount_cents"] == 1000
    assert body["entry"]["reason_label"] == "加押金"
    assert body["entry"]["note"] == "微信"
    assert body["player"]["deposit_cents"] == 1000


def test_refund_insufficient_rolls_back(client, admin_headers) -> None:
    player = new_player(client, admin_headers, "退款哥")
    add_money(client, admin_headers, player["id"], 1000)
    response = client.post(
        f"/api/v1/players/{player['id']}/refunds",
        json={"amount_cents": 1001},
        headers=admin_headers,
    )
    assert response.status_code == 400
    assert "押金不足" in response.json()["detail"]
    assert balance(client, admin_headers, player["id"]) == 1000

    ledger = client.get(
        f"/api/v1/players/{player['id']}/ledger", headers=admin_headers
    ).json()
    assert ledger["total"] == 1


def test_negative_account_cannot_refund(client, admin_headers) -> None:
    player = new_player(client, admin_headers, "负翁")
    add_money(client, admin_headers, player["id"], 100)
    create_session(client, admin_headers, [player["id"]], tea=300)
    assert balance(client, admin_headers, player["id"]) == -200

    refund = client.post(
        f"/api/v1/players/{player['id']}/refunds",
        json={"amount_cents": 1},
        headers=admin_headers,
    )
    assert refund.status_code == 400


def test_refund_exact_balance_ok(client, admin_headers) -> None:
    player = new_player(client, admin_headers, "退光了")
    add_money(client, admin_headers, player["id"], 1234)
    response = client.post(
        f"/api/v1/players/{player['id']}/refunds",
        json={"amount_cents": 1234},
        headers=admin_headers,
    )
    assert response.status_code == 201
    assert balance(client, admin_headers, player["id"]) == 0
    assert response.json()["entry"]["signed_amount_cents"] == -1234


def test_manual_deduct_endpoint_removed(client, admin_headers) -> None:
    player = new_player(client, admin_headers, "旧接口")
    response = client.post(
        f"/api/v1/players/{player['id']}/deductions",
        json={"amount_cents": 100},
        headers=admin_headers,
    )
    assert response.status_code == 404


def test_transfer_creates_pair_with_same_group(client, admin_headers) -> None:
    source = new_player(client, admin_headers, "转出者")
    target = new_player(client, admin_headers, "接收者")
    add_money(client, admin_headers, source["id"], 5000)

    body = client.post(
        "/api/v1/transfers",
        json={
            "from_player_id": source["id"],
            "to_player_id": target["id"],
            "amount_cents": 1500,
            "note": "帮朋友付",
        },
        headers=admin_headers,
    ).json()

    assert body["group_id"]
    assert body["out_entry"]["transfer_group_id"] == body["group_id"]
    assert body["in_entry"]["transfer_group_id"] == body["group_id"]
    assert body["out_entry"]["counterparty"]["id"] == target["id"]
    assert body["in_entry"]["counterparty"]["id"] == source["id"]
    assert body["out_entry"]["reason_label"] == "划押转出 → 接收者"
    assert body["in_entry"]["reason_label"] == "划押转入 ← 转出者"
    assert body["out_entry"]["signed_amount_cents"] == -1500
    assert body["in_entry"]["signed_amount_cents"] == 1500
    assert body["from_player"]["deposit_cents"] == 3500
    assert body["to_player"]["deposit_cents"] == 1500


def test_transfer_rejects_self(client, admin_headers) -> None:
    player = new_player(client, admin_headers, "自己划")
    add_money(client, admin_headers, player["id"], 100)
    response = client.post(
        "/api/v1/transfers",
        json={
            "from_player_id": player["id"],
            "to_player_id": player["id"],
            "amount_cents": 100,
        },
        headers=admin_headers,
    )
    assert response.status_code == 400
    assert "自己" in response.json()["detail"]


def test_transfer_may_go_negative(client, admin_headers) -> None:
    source = new_player(client, admin_headers, "划穿甲")
    target = new_player(client, admin_headers, "划穿乙")
    add_money(client, admin_headers, source["id"], 100)
    body = client.post(
        "/api/v1/transfers",
        json={
            "from_player_id": source["id"],
            "to_player_id": target["id"],
            "amount_cents": 300,
        },
        headers=admin_headers,
    ).json()
    assert body["from_player"]["deposit_cents"] == -200
    assert body["to_player"]["deposit_cents"] == 300


def test_ledger_balance_identity_enforced(client, admin_headers, admin) -> None:
    player = new_player(client, admin_headers, "坏人")
    with pytest.raises(IntegrityError):
        with dbmod.write_session() as session:
            session.execute(
                text(
                    """
                    INSERT INTO ledger (
                        player_id, batch_id, session_id, reason, amount_cents,
                        balance_before_cents, balance_after_cents,
                        counterparty_player_id, transfer_group_id, operator_id,
                        note, created_at
                    ) VALUES (
                        :pid, NULL, NULL, 'add_deposit', 100,
                        0, 999, NULL, NULL, :op, '', '2026-10-30T20:00:00+08:00'
                    )
                    """
                ),
                {"pid": player["id"], "op": admin["id"]},
            )


def test_operator_recorded(client, admin_headers, staff_headers, staff) -> None:
    player = new_player(client, admin_headers, "店员操作")
    body = client.post(
        f"/api/v1/players/{player['id']}/deposits",
        json={"amount_cents": 500},
        headers=staff_headers,
    ).json()
    assert body["entry"]["operator"]["id"] == staff["id"]
    assert body["entry"]["operator"]["display_name"] == "小美"


def test_missing_player_returns_404(client, admin_headers) -> None:
    response = client.post(
        "/api/v1/players/9999/deposits",
        json={"amount_cents": 100},
        headers=admin_headers,
    )
    assert response.status_code == 404


def test_unauthenticated_is_401(client) -> None:
    assert client.get("/api/v1/players").status_code == 401


def test_change_deposit_operator_requires_superadmin_grant_and_is_silent(
    client, superadmin_headers, admin_headers, staff_headers, admin, staff
) -> None:
    player = new_player(client, admin_headers, "改操作人玩家")
    # 玩家先处于负余额场景（模拟截图里 -99 加 30 变 -69）
    client.post(
        "/api/v1/sessions",
        json={"tea_fee_cents": 9900, "player_ids": [player["id"]]},
        headers=admin_headers,
    )
    dep = client.post(
        f"/api/v1/players/{player['id']}/deposits",
        json={"amount_cents": 3000},
        headers=admin_headers,
    ).json()
    entry_id = dep["entry"]["id"]

    # 未授权时连门店管理员也 403；门店 /users 不暴露该特殊权限字段
    assert (
        client.patch(
            f"/api/v1/ledger/entries/{entry_id}/operator",
            json={"operator_id": staff["id"]},
            headers=admin_headers,
        ).status_code
        == 403
    )
    store_users = client.get("/api/v1/users", headers=admin_headers).json()
    assert all("can_edit_ledger_operator" not in u for u in store_users)

    # 开发者在平台管理为 admin 开启定向权限
    patched = client.patch(
        f"/api/v1/platform/users/{admin['id']}",
        json={"can_edit_ledger_operator": True},
        headers=superadmin_headers,
    )
    assert patched.status_code == 200
    assert patched.json()["can_edit_ledger_operator"] is True
    assert client.get("/api/v1/auth/me", headers=admin_headers).json()["can_edit_ledger_operator"] is True
    assert client.get("/api/v1/auth/me", headers=staff_headers).json()["can_edit_ledger_operator"] is False

    with dbmod.read_session() as s:
        ledger_before = int(s.execute(text("SELECT COUNT(*) FROM ledger")).scalar() or 0)
        audit_before = int(s.execute(text("SELECT COUNT(*) FROM audit_logs")).scalar() or 0)

    # 原地修改看板汇总归属：admin -> staff（原流水 operator 保持 admin 不变！）
    res = client.patch(
        f"/api/v1/ledger/entries/{entry_id}/operator",
        json={"operator_id": staff["id"]},
        headers=admin_headers,
    )
    assert res.status_code == 200
    assert res.json()["entry"]["operator"]["id"] == admin["id"]
    assert res.json()["entry"]["summary_operator"]["id"] == staff["id"]

    # 不新增流水、不写审计痕迹、对账全绿
    with dbmod.read_session() as s:
        assert int(s.execute(text("SELECT COUNT(*) FROM ledger")).scalar() or 0) == ledger_before
        assert int(s.execute(text("SELECT COUNT(*) FROM audit_logs")).scalar() or 0) == audit_before
    assert client.get("/api/v1/reconcile", headers=admin_headers).json()["ok"] is True

    # 玩家流水抽屉 & 账本押金记录：显示操作人仍是 admin；仅授权人本人可见 summary_operator
    p_ledger_admin = client.get(f"/api/v1/players/{player['id']}/ledger", headers=admin_headers).json()["items"]
    dep_row_admin = next(item for item in p_ledger_admin if item["id"] == entry_id)
    assert dep_row_admin["operator"]["id"] == admin["id"]
    assert dep_row_admin["summary_operator"]["id"] == staff["id"]

    p_ledger_staff = client.get(f"/api/v1/players/{player['id']}/ledger", headers=staff_headers).json()["items"]
    dep_row_staff = next(item for item in p_ledger_staff if item["id"] == entry_id)
    assert dep_row_staff["operator"]["id"] == admin["id"]
    assert "summary_operator" not in dep_row_staff

    rec_staff = client.get("/api/v1/records/deposits", headers=staff_headers).json()["items"]
    rec_row_staff = next(item for item in rec_staff if item["id"] == entry_id)
    assert rec_row_staff["operator"]["id"] == admin["id"]
    assert "summary_operator" not in rec_row_staff

    # 账本按原操作人筛选统计条保持按原操作人（admin）不变
    rec_op_sum = client.get(
        f"/api/v1/records/operator-summary?operator_id={admin['id']}",
        headers=admin_headers,
    ).json()
    assert rec_op_sum["add_deposit_cents"] == 3000

    # 经营看板「时段操作人汇总」中 +30 已归属到 staff，admin 变为 0
    summary = client.get("/api/v1/summary/operators", headers=admin_headers).json()["rows"]
    by_id = {row["user"]["id"]: row for row in summary}
    assert by_id[admin["id"]]["add_deposit_cents"] == 0
    assert by_id[staff["id"]]["add_deposit_cents"] == 3000

    # 顶部打卡（actual=true）仍按实际操作人（admin）统计
    actual_summary = client.get(
        "/api/v1/summary/operators?actual=true", headers=admin_headers
    ).json()["rows"]
    actual_by_id = {row["user"]["id"]: row for row in actual_summary}
    assert actual_by_id[admin["id"]]["add_deposit_cents"] == 3000
    assert actual_by_id[staff["id"]]["add_deposit_cents"] == 0

    # 重复改给同一个汇总归属人报错 400
    assert (
        client.patch(
            f"/api/v1/ledger/entries/{entry_id}/operator",
            json={"operator_id": staff["id"]},
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 支持二次改回本人（恢复默认归属）
    revert = client.patch(
        f"/api/v1/ledger/entries/{entry_id}/operator",
        json={"operator_id": admin["id"]},
        headers=admin_headers,
    )
    assert revert.status_code == 200
    assert revert.json()["entry"]["operator"]["id"] == admin["id"]
    assert "summary_operator" not in revert.json()["entry"]
    summary_after = client.get("/api/v1/summary/operators", headers=admin_headers).json()["rows"]
    by_id_after = {row["user"]["id"]: row for row in summary_after}
    assert by_id_after[admin["id"]]["add_deposit_cents"] == 3000
    assert by_id_after[staff["id"]]["add_deposit_cents"] == 0


def test_change_deposit_operator_guards(
    client, superadmin_headers, admin_headers, staff_headers, admin, staff
) -> None:
    client.patch(
        f"/api/v1/platform/users/{admin['id']}",
        json={"can_edit_ledger_operator": True},
        headers=superadmin_headers,
    )
    player = new_player(client, admin_headers, "护栏测试玩家")
    dep = client.post(
        f"/api/v1/players/{player['id']}/deposits",
        json={"amount_cents": 5000},
        headers=admin_headers,
    ).json()["entry"]
    ref = client.post(
        f"/api/v1/players/{player['id']}/refunds",
        json={"amount_cents": 1000},
        headers=admin_headers,
    ).json()["entry"]
    staff_dep = client.post(
        f"/api/v1/players/{player['id']}/deposits",
        json={"amount_cents": 2000},
        headers=staff_headers,
    ).json()["entry"]

    # 不能改退押金
    assert (
        client.patch(
            f"/api/v1/ledger/entries/{ref['id']}/operator",
            json={"operator_id": staff["id"]},
            headers=admin_headers,
        ).status_code
        == 400
    )
    # 不能改他人名下加押金
    assert (
        client.patch(
            f"/api/v1/ledger/entries/{staff_dep['id']}/operator",
            json={"operator_id": admin["id"]},
            headers=admin_headers,
        ).status_code
        == 403
    )
    # 不能改给自己
    assert (
        client.patch(
            f"/api/v1/ledger/entries/{dep['id']}/operator",
            json={"operator_id": admin["id"]},
            headers=admin_headers,
        ).status_code
        == 400
    )
    # 目标停用拒绝
    client.patch(
        f"/api/v1/platform/users/{staff['id']}",
        json={"is_active": False},
        headers=superadmin_headers,
    )
    assert (
        client.patch(
            f"/api/v1/ledger/entries/{dep['id']}/operator",
            json={"operator_id": staff["id"]},
            headers=admin_headers,
        ).status_code
        == 400
    )

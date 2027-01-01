"""发工资：金额=区间分红、不触发充值活动、每人每工资日防重、撤销受限、仅管理员。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app import db as dbmod
from app.models import SalaryPayment
from app.services import salary as salary_service
from tests.conftest import create_merchant_direct, create_user_direct
from tests.test_bonus import add_campaign
from tests.test_players import new_player
from tests.test_sessions import create_session

CN = timezone(timedelta(hours=8))
TODAY = datetime.now(CN).date().isoformat()


def _preview(client, headers, date_from=TODAY, date_to=TODAY):
    return client.get(
        "/api/v1/salary/preview",
        params={"date_from": date_from, "date_to": date_to},
        headers=headers,
    )


def _pay(client, headers, user_ids, date_from=TODAY, date_to=TODAY, note=""):
    return client.post(
        "/api/v1/salary/pay",
        json={"date_from": date_from, "date_to": date_to, "user_ids": user_ids, "note": note},
        headers=headers,
    )


def _bind(client, headers, user_id, player_id):
    return client.post(
        "/api/v1/salary/bind",
        json={"user_id": user_id, "player_id": player_id},
        headers=headers,
    )


def _wallet_balance(client, headers, game_id: str) -> tuple[int, int]:
    body = client.get(
        "/api/v1/players", params={"keyword": game_id}, headers=headers
    ).json()
    row = next((item for item in body["items"] if item["game_id"] == game_id), None)
    assert row is not None, body
    return int(row["deposit_cents"]), int(row["bonus_cents"])


def _staff_with_dividend(client, staff_headers) -> int:
    """让 staff 开一局（tea=300，2 人）→ 分红 300 分。返回该员工 id。"""
    a = new_player(client, staff_headers, "客A")
    b = new_player(client, staff_headers, "客B")
    create_session(client, staff_headers, [a["id"], b["id"]], tea=300)
    return None


def test_pay_amount_equals_dividend_and_campaign_off(client, admin_headers, admin, staff) -> None:
    _staff_with_dividend(client, staff["headers"])
    wallet = new_player(client, admin_headers, "小美钱包")
    # 若发工资走了充值活动，300 分会命中满 100 送 50；关掉后不应产生赠金
    add_campaign(client, admin_headers, 100, 50)

    assert _bind(client, admin_headers, staff["id"], wallet["id"]).status_code == 200

    preview = _preview(client, admin_headers).json()
    item = next(x for x in preview["items"] if x["user_id"] == staff["id"])
    assert item["amount_cents"] == 300
    assert item["salary_player_game_id"] == "小美钱包"
    assert item["paid"] is False

    paid = _pay(client, admin_headers, [staff["id"]])
    assert paid.status_code == 201, paid.text
    assert paid.json()["lines"][0]["amount_cents"] == 300

    deposit, bonus = _wallet_balance(client, admin_headers, "小美钱包")
    assert deposit == 300
    assert bonus == 0  # apply_campaign=False：发工资不触发充值活动赠金

    # 再预览：本工资日已发
    preview2 = _preview(client, admin_headers).json()
    item2 = next(x for x in preview2["items"] if x["user_id"] == staff["id"])
    assert item2["paid"] is True
    assert item2["paid_amount_cents"] == 300


def test_dedup_same_person_same_wage_day(client, admin_headers, staff) -> None:
    _staff_with_dividend(client, staff["headers"])
    wallet = new_player(client, admin_headers, "钱包1")
    _bind(client, admin_headers, staff["id"], wallet["id"])

    assert _pay(client, admin_headers, [staff["id"]]).status_code == 201
    again = _pay(client, admin_headers, [staff["id"]])
    assert again.status_code == 400
    assert "已发过" in again.json()["detail"]


def test_pay_requires_binding(client, admin_headers, staff) -> None:
    _staff_with_dividend(client, staff["headers"])
    resp = _pay(client, admin_headers, [staff["id"]])
    assert resp.status_code == 400
    assert "还没有绑定" in resp.json()["detail"]


def test_pay_zero_dividend_not_listed(client, admin_headers, staff) -> None:
    # 没有任何局，工资为 0，预览里不该出现，pay 也不该发
    preview = _preview(client, admin_headers).json()
    assert not any(x["user_id"] == staff["id"] for x in preview["items"])
    assert _pay(client, admin_headers, [staff["id"]]).status_code == 400


def test_void_batch_restores_and_allows_repay(client, admin_headers, staff) -> None:
    _staff_with_dividend(client, staff["headers"])
    wallet = new_player(client, admin_headers, "钱包2")
    _bind(client, admin_headers, staff["id"], wallet["id"])

    paid = _pay(client, admin_headers, [staff["id"]]).json()
    assert _wallet_balance(client, admin_headers, "钱包2") == (300, 0)

    voided = client.post(
        "/api/v1/salary/void", json={"batch_id": paid["batch_id"]}, headers=admin_headers
    )
    assert voided.status_code == 201, voided.text
    assert _wallet_balance(client, admin_headers, "钱包2") == (0, 0)

    # 冲销后可重新发
    assert _pay(client, admin_headers, [staff["id"]]).status_code == 201


def test_void_blocked_when_wage_consumed(client, admin_headers, staff) -> None:
    _staff_with_dividend(client, staff["headers"])
    wallet = new_player(client, admin_headers, "钱包3")
    _bind(client, admin_headers, staff["id"], wallet["id"])
    paid = _pay(client, admin_headers, [staff["id"]]).json()

    # 把工资花掉（开一局扣茶水），余额不足以退，撤销应被拒
    create_session(client, admin_headers, [wallet["id"]], tea=300)
    voided = client.post(
        "/api/v1/salary/void", json={"batch_id": paid["batch_id"]}, headers=admin_headers
    )
    assert voided.status_code == 400


def test_staff_cannot_pay(client, staff_headers) -> None:
    assert _preview(client, staff_headers).status_code == 403
    assert _pay(client, staff_headers, [1]).status_code == 403


def test_cross_merchant_bind_rejected(client, admin_headers) -> None:
    other_merchant = create_merchant_direct("隔壁店")
    other_user = create_user_direct("other-boss", "admin", merchant_id=other_merchant)
    resp = _bind(client, admin_headers, other_user["id"], 1)
    assert resp.status_code == 404


def _insert_payment(
    merchant_id: int,
    user_id: int,
    player_id: int,
    period_end: str,
    wage_date: str,
    batch_id: str,
    voided: bool = False,
) -> None:
    with dbmod.write_session() as session:
        session.add(
            SalaryPayment(
                merchant_id=merchant_id,
                user_id=user_id,
                player_id=player_id,
                amount_cents=300,
                wage_date=wage_date,
                period_start="2026-11-18T07:00:00+08:00",
                period_end=period_end,
                batch_id=batch_id,
                created_at="2026-11-19T07:04:00+08:00",
                voided_at="2026-11-19T09:00:00+08:00" if voided else None,
            )
        )


def test_next_window_defaults_without_history(client, admin) -> None:
    now_dt = datetime(2026, 11, 20, 9, 0, tzinfo=CN)
    with dbmod.write_session() as session:
        window = salary_service.next_window(session, admin["merchant_id"], now_dt)
    assert window["source"] == "default"
    assert window["start"] == "2026-11-19T08:00:00"
    assert window["end"] == "2026-11-20T08:00:00"


def test_next_window_continues_from_last_paid(client, admin) -> None:
    wallet = new_player(client, admin["headers"], "工资钱包")
    _insert_payment(
        admin["merchant_id"], admin["id"], wallet["id"],
        "2026-11-19T07:03:59+08:00", "2026-11-19", "b1",
    )
    now_dt = datetime(2026, 11, 20, 9, 0, tzinfo=CN)
    with dbmod.write_session() as session:
        window = salary_service.next_window(session, admin["merchant_id"], now_dt)
    assert window["source"] == "last_paid"
    # 上次结束在 07:03:59，续接从 07:04:00 起，无缝不重叠
    assert window["start"] == "2026-11-19T07:04:00"
    assert window["end"] == "2026-11-20T08:00:00"


def test_next_window_ignores_voided_batch(client, admin) -> None:
    wallet = new_player(client, admin["headers"], "工资钱包2")
    _insert_payment(
        admin["merchant_id"], admin["id"], wallet["id"],
        "2026-11-19T07:03:59+08:00", "2026-11-19", "b2", voided=True,
    )
    now_dt = datetime(2026, 11, 20, 9, 0, tzinfo=CN)
    with dbmod.write_session() as session:
        window = salary_service.next_window(session, admin["merchant_id"], now_dt)
    assert window["source"] == "default"


def test_next_window_uses_now_when_anchor_past_morning(client, admin) -> None:
    wallet = new_player(client, admin["headers"], "工资钱包3")
    _insert_payment(
        admin["merchant_id"], admin["id"], wallet["id"],
        "2026-11-20T12:00:00+08:00", "2026-11-20", "b3",
    )
    now_dt = datetime(2026, 11, 20, 14, 48, 30, tzinfo=CN)
    with dbmod.write_session() as session:
        window = salary_service.next_window(session, admin["merchant_id"], now_dt)
    assert window["source"] == "last_paid"
    assert window["start"] == "2026-11-20T12:00:01"
    assert window["end"] == "2026-11-20T14:48:30"


def test_next_window_endpoint(client, admin_headers, staff_headers) -> None:
    body = client.get("/api/v1/salary/next-window", headers=admin_headers)
    assert body.status_code == 200
    data = body.json()
    assert data["source"] == "default"
    assert data["end"] == f"{TODAY}T08:00:00"
    assert (
        client.get("/api/v1/salary/next-window", headers=staff_headers).status_code == 403
    )


def test_since_last_pay_window_for_staff_and_isolation(
    client, admin, admin_headers, staff_headers
) -> None:
    from app.services import summary as summary_service

    # 无历史发薪：回落昨天 08:00 ~ 现在，且不返回 handover
    now_dt = datetime(2026, 11, 20, 16, 10, 5, tzinfo=CN)
    with dbmod.write_session() as session:
        empty_w = summary_service.since_last_pay_window(
            session, admin["merchant_id"], now_dt
        )
    assert empty_w["source"] == "default"
    assert empty_w["start"] == "2026-11-19T08:00:00"
    assert empty_w["end"] == "2026-11-20T16:10:05"
    assert "handover" not in empty_w

    # 有未撤销发薪：起点精确接上次发薪结束 +1 秒，终点为现在（不截到 08:00）
    wallet = new_player(client, admin_headers, "店员查询钱包")
    _insert_payment(
        admin["merchant_id"], admin["id"], wallet["id"],
        "2026-11-20T08:58:00+08:00", "2026-11-20", "sp1",
    )
    # 已撤销的更晚批次应忽略
    _insert_payment(
        admin["merchant_id"], admin["id"], wallet["id"],
        "2026-11-20T12:00:00+08:00", "2026-11-20", "sp_void", voided=True,
    )
    # 其他商家的发薪记录不得串过来
    other_mid = create_merchant_direct("另一门店")
    other_admin = create_user_direct("other_sp_admin", merchant_id=other_mid)
    other_wallet = new_player(client, other_admin["headers"], "他店钱包")
    _insert_payment(
        other_mid, other_admin["id"], other_wallet["id"],
        "2026-11-20T15:00:00+08:00", "2026-11-20", "sp_other",
    )

    with dbmod.write_session() as session:
        w = summary_service.since_last_pay_window(session, admin["merchant_id"], now_dt)
    assert w["source"] == "last_paid"
    assert w["start"] == "2026-11-20T08:58:01"
    assert w["end"] == "2026-11-20T16:10:05"

    # 店员接口可读、无 handover 敏感字段
    res = client.get("/api/v1/summary/since-last-pay", headers=staff_headers)
    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "last_paid"
    assert body["start"] == "2026-11-20T08:58:01"
    assert "handover" not in body


def test_records_list_filters_void_and_isolation(
    client, admin_headers, admin, staff, staff_headers
) -> None:
    # 店员无权查看发薪记录
    assert client.get("/api/v1/salary/records", headers=staff_headers).status_code == 403

    # 初始为空
    empty = client.get("/api/v1/salary/records", headers=admin_headers)
    assert empty.status_code == 200
    assert empty.json()["total"] == 0
    assert empty.json()["items"] == []
    assert empty.json()["summary"]["live_total_cents"] == 0

    # 让 staff 与 admin 各开一局（各自产生 300 分分红）
    p1 = new_player(client, admin_headers, "发薪客A")
    p2 = new_player(client, admin_headers, "发薪客B")
    create_session(client, staff["headers"], [p1["id"], p2["id"]], tea=300)
    create_session(client, admin_headers, [p1["id"], p2["id"]], tea=300)
    w_staff = new_player(client, admin_headers, "员工钱包")
    w_admin = new_player(client, admin_headers, "店长钱包")
    _bind(client, admin_headers, staff["id"], w_staff["id"])
    _bind(client, admin_headers, admin["id"], w_admin["id"])

    # 第一批：同时给两个人发今天工资，然后整批撤销
    batch1 = _pay(
        client, admin_headers, [staff["id"], admin["id"]], note="首批发错"
    ).json()
    assert (
        client.post(
            "/api/v1/salary/void",
            json={"batch_id": batch1["batch_id"], "note": "时间选错"},
            headers=admin_headers,
        ).status_code
        == 201
    )

    # 第二批：只给 staff 重发今天工资
    batch2 = _pay(client, admin_headers, [staff["id"]], note="重发正确").json()

    # 另一家商家也插入一条记录，确保跨商家隔离
    other_merchant = create_merchant_direct("其他店")
    other_user = create_user_direct("other-a", "admin", merchant_id=other_merchant)
    other_player = new_player(client, other_user["headers"], "他店钱包")
    _insert_payment(
        other_merchant,
        other_user["id"],
        other_player["id"],
        f"{TODAY}T23:59:59+08:00",
        TODAY,
        "other-batch",
    )

    all_resp = client.get("/api/v1/salary/records", headers=admin_headers).json()
    assert all_resp["total"] == 2
    assert all_resp["summary"]["live_total_cents"] == 300
    assert all_resp["summary"]["live_batch_count"] == 1
    assert all_resp["summary"]["live_payment_count"] == 1
    assert all_resp["summary"]["voided_total_cents"] == 600
    assert all_resp["summary"]["voided_payment_count"] == 2

    # 最新批次在前
    first, second = all_resp["items"]
    assert first["batch_id"] == batch2["batch_id"]
    assert first["status"] == "live"
    assert first["people_count"] == 1
    assert first["total_cents"] == 300
    assert first["paid_by"]["id"] == admin["id"]
    assert first["lines"][0]["player"]["game_id"] == "员工钱包"

    assert second["batch_id"] == batch1["batch_id"]
    assert second["status"] == "voided"
    assert second["people_count"] == 2
    assert second["total_cents"] == 600
    assert second["voided_by"]["id"] == admin["id"]

    # 按状态、按店员、按日期筛选
    live_only = client.get(
        "/api/v1/salary/records", params={"status": "live"}, headers=admin_headers
    ).json()
    assert live_only["total"] == 1
    assert live_only["items"][0]["batch_id"] == batch2["batch_id"]

    admin_only = client.get(
        "/api/v1/salary/records", params={"user_id": admin["id"]}, headers=admin_headers
    ).json()
    assert admin_only["total"] == 1
    assert admin_only["items"][0]["batch_id"] == batch1["batch_id"]
    assert admin_only["summary"]["voided_total_cents"] == 300

    future_only = client.get(
        "/api/v1/salary/records",
        params={"date_from": "2099-01-01", "date_to": "2099-12-31"},
        headers=admin_headers,
    ).json()
    assert future_only["total"] == 0

    # 分页
    p1 = client.get(
        "/api/v1/salary/records",
        params={"page": 1, "page_size": 1},
        headers=admin_headers,
    ).json()
    assert p1["total"] == 2
    assert len(p1["items"]) == 1
    assert p1["items"][0]["batch_id"] == batch2["batch_id"]


def test_salary_uses_per_user_dividend_rate(client, admin_headers, admin, staff) -> None:
    """发工资与发薪预览直接按各自生效的个人分红比例重算金额。"""
    client.patch(
        f"/api/v1/users/{staff['id']}",
        json={"dividend_rate_percent": 30},
        headers=admin_headers,
    )
    client.patch(
        f"/api/v1/users/{admin['id']}",
        json={"dividend_rate_percent": 70},
        headers=admin_headers,
    )
    a = new_player(client, admin_headers, "工资比例客A")
    b = new_player(client, admin_headers, "工资比例客B")
    # 各开 1 局 2 人 * 500 = 1000 茶水
    create_session(client, staff["headers"], [a["id"], b["id"]], tea=500)
    create_session(client, admin_headers, [a["id"], b["id"]], tea=500)

    w_staff = new_player(client, admin_headers, "员工比例钱包")
    w_admin = new_player(client, admin_headers, "店长比例钱包")
    _bind(client, admin_headers, staff["id"], w_staff["id"])
    _bind(client, admin_headers, admin["id"], w_admin["id"])

    prev = _preview(client, admin_headers).json()
    prev_map = {item["user_id"]: item["amount_cents"] for item in prev["items"]}
    assert prev_map[staff["id"]] == 300
    assert prev_map[admin["id"]] == 700

    paid = _pay(client, admin_headers, [staff["id"], admin["id"]]).json()
    paid_map = {line["user_id"]: line["amount_cents"] for line in paid["lines"]}
    assert paid_map == {staff["id"]: 300, admin["id"]: 700}
    assert _wallet_balance(client, admin_headers, "员工比例钱包") == (300, 0)
    assert _wallet_balance(client, admin_headers, "店长比例钱包") == (700, 0)


def test_can_pay_salary_permission_controlled_by_superadmin(
    client, admin_headers, superadmin, staff
) -> None:
    """新建管理员默认无发工资权限，由超管开启后可用；账本发薪记录与频道收支仍对所有管理员开放。"""
    # 超管新建一个管理员账号 gz（默认 can_pay_salary=False）
    created = client.post(
        "/api/v1/platform/merchants/1/users",
        json={
            "username": "gzpay",
            "password": "Password123!",
            "display_name": "财务gz",
            "role": "admin",
        },
        headers=superadmin["headers"],
    )
    assert created.status_code == 201
    gz = created.json()
    assert gz["can_pay_salary"] is False

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "gzpay", "password": "Password123!"},
    )
    assert login.status_code == 200
    assert login.json()["user"]["can_pay_salary"] is False
    gz_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=gz_headers).json()["can_pay_salary"] is False

    # 未开启发工资权限时：看板发薪相关接口全返回 403
    assert _preview(client, gz_headers).status_code == 403
    assert client.get("/api/v1/salary/next-window", headers=gz_headers).status_code == 403
    assert _bind(client, gz_headers, staff["id"], None).status_code == 403
    assert _pay(client, gz_headers, [staff["id"]]).status_code == 403

    # 但【账本 → 发薪记录】和【频道收支】不受发工资权限限制，普通管理员仍可访问
    assert client.get("/api/v1/salary/records", headers=gz_headers).status_code == 200
    assert client.get("/api/v1/channel-finance", headers=gz_headers).status_code == 200

    # 超管给店员开发工资权限应被拒绝
    bad_staff = client.patch(
        f"/api/v1/platform/users/{staff['id']}",
        json={"can_pay_salary": True},
        headers=superadmin["headers"],
    )
    assert bad_staff.status_code == 400

    # 超管给 gz 管理员开启发工资权限 -> 立即生效
    grant = client.patch(
        f"/api/v1/platform/users/{gz['id']}",
        json={"can_pay_salary": True},
        headers=superadmin["headers"],
    )
    assert grant.status_code == 200
    assert grant.json()["can_pay_salary"] is True
    assert client.get("/api/v1/auth/me", headers=gz_headers).json()["can_pay_salary"] is True
    assert _preview(client, gz_headers).status_code == 200
    assert client.get("/api/v1/salary/next-window", headers=gz_headers).status_code == 200

    # 降级为店员时自动回收发工资权限
    demote = client.patch(
        f"/api/v1/platform/users/{gz['id']}",
        json={"role": "staff"},
        headers=superadmin["headers"],
    )
    assert demote.status_code == 200
    assert demote.json()["can_pay_salary"] is False


def test_next_window_smart_handover_detection(client, admin_headers, admin, staff) -> None:
    """智能识别早晚班交接点：干净交接空窗、08:00 落空窗、夜班加班重叠与剔除发薪流水。"""
    from app.models import GameSession, LedgerEntry

    morning_op = create_user_direct("morning_a", role="admin", display_name="早班伊宝")
    player = new_player(client, admin_headers, "交接测试玩家")

    def seed_ledger(
        day: str,
        entries: list[tuple[str, int, str, int | None]],
        *,
        salary_idx: int | None = None,
    ) -> None:
        with dbmod.write_session() as session:
            # 清理之前测试残留的该日流水，保持各场景独立
            for row in list(
                session.query(LedgerEntry)
                .filter(LedgerEntry.merchant_id == 1, LedgerEntry.created_at >= f"{day}T00:00:00")
                .all()
            ):
                session.delete(row)
            session.flush()
            bal = 0
            sid_seq = 90000
            for idx, (hhmmss, op_id, reason, custom_sid) in enumerate(entries):
                sid = custom_sid
                if reason == "normal_deduct" and sid is None:
                    sid_seq += 1
                    gs = GameSession(
                        merchant_id=1,
                        name=f"局{sid_seq}",
                        played_at=f"{day}T{hhmmss}+08:00",
                        tea_fee_cents=300,
                        note="",
                        operator_id=op_id,
                        player_count=1,
                        created_at=f"{day}T{hhmmss}+08:00",
                    )
                    session.add(gs)
                    session.flush()
                    sid = gs.id
                amt = 300
                before = bal
                after = bal + amt if reason == "add_deposit" else bal - amt
                bal = after
                le = LedgerEntry(
                    merchant_id=1,
                    player_id=player["id"],
                    session_id=sid,
                    reason=reason,
                    amount_cents=amt,
                    balance_before_cents=before,
                    balance_after_cents=after,
                    bonus_amount_cents=0,
                    deposit_after_cents=after,
                    bonus_after_cents=0,
                    operator_id=op_id,
                    note="test",
                    created_at=f"{day}T{hhmmss}+08:00",
                )
                session.add(le)
                session.flush()
                if salary_idx is not None and idx == salary_idx:
                    session.add(
                        SalaryPayment(
                            merchant_id=1,
                            user_id=staff["id"],
                            player_id=player["id"],
                            amount_cents=amt,
                            wage_date="2026-12-01",
                            period_start="2026-12-01T08:00:00+08:00",
                            period_end="2026-12-02T08:00:00+08:00",
                            batch_id=f"b-{day}",
                            ledger_entry_id=le.id,
                            note="工资",
                            created_at=f"{day}T{hhmmss}+08:00",
                        )
                    )

    # 场景 1（类似 12/11）：夜班 staff 03:00 开局、07:52:50 收尾；早班 morning_op 07:54:20 开局 => 07:53:00
    seed_ledger(
        "2026-12-11",
        [
            ("03:00:00", staff["id"], "normal_deduct", None),
            ("07:52:50", staff["id"], "refund", None),
            ("07:54:20", morning_op["id"], "normal_deduct", None),
        ],
    )
    with dbmod.read_session() as session:
        w1 = salary_service.next_window(
            session, 1, now_dt=datetime(2026, 12, 11, 10, 0, tzinfo=CN)
        )
    assert w1["end"] == "2026-12-11T07:53:00"
    assert w1["handover"]["mode"] == "handover_gap"
    assert w1["handover"]["overlap"] is False
    assert len(w1["handover"]["events"]) == 3

    # 场景 2（类似 12/04）：夜班 07:24:01 结束，早班 08:09:21 开局 => 08:00:00 正好在空窗内保持 08:00:00
    seed_ledger(
        "2026-12-12",
        [
            ("02:30:00", staff["id"], "normal_deduct", None),
            ("07:24:01", staff["id"], "normal_deduct", None),
            ("08:09:21", morning_op["id"], "normal_deduct", None),
        ],
    )
    with dbmod.read_session() as session:
        w2 = salary_service.next_window(
            session, 1, now_dt=datetime(2026, 12, 12, 10, 0, tzinfo=CN)
        )
    assert w2["end"] == "2026-12-12T08:00:00"
    assert w2["handover"]["mode"] == "default_in_gap"

    # 场景 3（类似 12/05 重叠）：早班 08:39:43 提前开局，夜班 09:01:17 仍在开局且 09:10:50 收尾，早班 09:11:26 继续
    # 同时在 09:05:00 插入一条发工资流水（由 admin 操作），不应被误判
    seed_ledger(
        "2026-12-13",
        [
            ("03:10:00", staff["id"], "normal_deduct", None),
            ("08:39:43", morning_op["id"], "normal_deduct", None),
            ("09:01:17", staff["id"], "normal_deduct", None),
            ("09:05:00", admin["id"], "add_deposit", None),
            ("09:10:50", staff["id"], "refund", None),
            ("09:11:26", morning_op["id"], "refund", None),
        ],
        salary_idx=3,
    )
    with dbmod.read_session() as session:
        w3 = salary_service.next_window(
            session, 1, now_dt=datetime(2026, 12, 13, 10, 0, tzinfo=CN)
        )
    assert w3["end"] == "2026-12-13T09:11:00"
    assert w3["handover"]["mode"] == "overlap_night_end"
    assert w3["handover"]["overlap"] is True
    assert w3["handover"]["alt_end"] == "2026-12-13T08:39:42"


def test_salary_pay_and_void_excluded_from_dashboard_summary_and_overview(
    client, admin_headers, admin, staff
) -> None:
    """发工资与撤销工资产生的押金流水不计入看板汇总与今日实时；纯发薪号自动全 0 不显示，账本原始流水仍保留。"""
    gz = create_user_direct(
        "gz_payer",
        role="admin",
        display_name="发薪专员",
        can_pay_salary=True,
    )
    p1 = new_player(client, admin_headers, "顾客甲")
    p2 = new_player(client, admin_headers, "顾客乙")
    w_staff = new_player(client, admin_headers, "店员工资户")
    w_admin = new_player(client, admin_headers, "店长工资户")

    # 顾客交押金：staff 收 2000，admin 收 3000（模拟既上班又可能发薪的店长）
    assert (
        client.post(
            f"/api/v1/players/{p1['id']}/deposits",
            json={"amount_cents": 2000, "note": "顾客充值"},
            headers=staff["headers"],
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/players/{p2['id']}/deposits",
            json={"amount_cents": 3000, "note": "顾客充值"},
            headers=admin_headers,
        ).status_code
        == 201
    )

    # staff 与 admin 各开一局 1000 分茶水（50% -> 各得分红 500 分）
    create_session(client, staff["headers"], [p1["id"], p2["id"]], tea=500)
    create_session(client, admin_headers, [p1["id"], p2["id"]], tea=500)

    assert (
        client.post(
            "/api/v1/salary/bind",
            json={"user_id": staff["id"], "player_id": w_staff["id"]},
            headers=gz["headers"],
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/salary/bind",
            json={"user_id": admin["id"], "player_id": w_admin["id"]},
            headers=gz["headers"],
        ).status_code
        == 200
    )

    # 纯发薪账号 gz 给 staff 发工资 500；既上班又发薪的 admin 给自己发工资 500
    pay1 = client.post(
        "/api/v1/salary/pay",
        json={"date_from": TODAY, "date_to": TODAY, "user_ids": [staff["id"]]},
        headers=gz["headers"],
    )
    assert pay1.status_code == 201
    b1 = pay1.json()["batch_id"]

    pay2 = client.post(
        "/api/v1/salary/pay",
        json={"date_from": TODAY, "date_to": TODAY, "user_ids": [admin["id"]]},
        headers=admin_headers,
    )
    assert pay2.status_code == 201
    b2 = pay2.json()["batch_id"]

    # 1) 看板时段汇总：收押金应只有顾客的 2000 + 3000 = 5000，不含发工资的 1000
    summary = client.get(
        "/api/v1/summary/operators",
        params={"date_from": TODAY, "date_to": TODAY},
        headers=admin_headers,
    ).json()
    by_uid = {row["user"]["id"]: row for row in summary["rows"]}
    assert by_uid[gz["id"]]["add_deposit_cents"] == 0
    assert by_uid[gz["id"]]["refund_cents"] == 0
    assert by_uid[gz["id"]]["cash_diff_cents"] == 0
    assert by_uid[admin["id"]]["add_deposit_cents"] == 3000
    assert by_uid[staff["id"]]["add_deposit_cents"] == 2000
    assert summary["totals"]["add_deposit_cents"] == 5000
    assert summary["totals"]["refund_cents"] == 0
    assert summary["totals"]["cash_diff_cents"] == 5000

    # 2) 看板顶部今日实时（/overview）：同步排除发薪流水
    ov = client.get("/api/v1/overview", headers=admin_headers).json()
    assert ov["today"]["add_deposit_cents"] == 5000
    assert ov["today"]["refund_cents"] == 0
    assert ov["today"]["cash_diff_cents"] == 5000

    # 3) 撤销两批工资后，撤销产生的退押金同样不计入汇总与今日实时
    assert (
        client.post(
            "/api/v1/salary/void",
            json={"batch_id": b1, "note": "撤回测试"},
            headers=gz["headers"],
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/salary/void",
            json={"batch_id": b2, "note": "撤回测试2"},
            headers=admin_headers,
        ).status_code
        == 201
    )
    summary2 = client.get(
        "/api/v1/summary/operators",
        params={"date_from": TODAY, "date_to": TODAY},
        headers=admin_headers,
    ).json()
    by_uid2 = {row["user"]["id"]: row for row in summary2["rows"]}
    assert by_uid2[gz["id"]]["add_deposit_cents"] == 0
    assert by_uid2[gz["id"]]["refund_cents"] == 0
    assert by_uid2[admin["id"]]["add_deposit_cents"] == 3000
    assert by_uid2[admin["id"]]["refund_cents"] == 0
    assert summary2["totals"]["add_deposit_cents"] == 5000
    assert summary2["totals"]["refund_cents"] == 0

    ov2 = client.get("/api/v1/overview", headers=admin_headers).json()
    assert ov2["today"]["add_deposit_cents"] == 5000
    assert ov2["today"]["refund_cents"] == 0

    # 4) 账本原始押金记录仍完整保留发工资与撤销工资流水
    gz_records = client.get(
        "/api/v1/records/deposits",
        params={"operator_id": gz["id"], "date_from": TODAY, "date_to": TODAY},
        headers=admin_headers,
    ).json()
    assert gz_records["total"] == 2
    reasons = {item["reason"] for item in gz_records["items"]}
    assert reasons == {"add_deposit", "refund"}


def test_salary_wechat_transfer_mixed_batch_void_and_only_wechat_batch(
    client, admin_headers, admin, staff
) -> None:
    """微信转账发工资：持久化记忆、不入押金、同批记账与整批撤销、防重发、锁撤回场次、纯微信批次显示经办人。"""
    a = new_player(client, admin_headers, "微信薪客A")
    b = new_player(client, admin_headers, "微信薪客B")
    # admin 开 1 局 2*400=800 茶水（分红 400）；staff 开 1 局 2*300=600 茶水（分红 300）
    s_admin = create_session(client, admin_headers, [a["id"], b["id"]], tea=400)
    s_staff = create_session(client, staff["headers"], [a["id"], b["id"]], tea=300)

    admin_wallet = new_player(client, admin_headers, "店长押金钱包")
    assert _bind(client, admin_headers, admin["id"], admin_wallet["id"]).status_code == 200

    # 将 staff 设为微信转账，确认持久记忆且清空绑定玩家
    bind_wx = client.post(
        "/api/v1/salary/bind",
        json={"user_id": staff["id"], "player_id": None, "pay_method": "wechat"},
        headers=admin_headers,
    )
    assert bind_wx.status_code == 200, bind_wx.text
    assert bind_wx.json()["salary_pay_method"] == "wechat"
    assert bind_wx.json()["salary_player_id"] is None

    prev = _preview(client, admin_headers).json()
    by_uid = {item["user_id"]: item for item in prev["items"]}
    assert by_uid[admin["id"]]["salary_pay_method"] == "deposit"
    assert by_uid[admin["id"]]["amount_cents"] == 400
    assert by_uid[staff["id"]]["salary_pay_method"] == "wechat"
    assert by_uid[staff["id"]]["salary_player_id"] is None
    assert by_uid[staff["id"]]["amount_cents"] == 300

    # 1. 混合批次发放（押金 400 + 微信 300）
    paid = _pay(client, admin_headers, [admin["id"], staff["id"]], note="混合发薪测试")
    assert paid.status_code == 201, paid.text
    pd = paid.json()
    batch_id = pd["batch_id"]
    assert pd["total_cents"] == 700
    assert pd["deposit_total_cents"] == 400
    assert pd["wechat_total_cents"] == 300
    # 频道收入 = 总茶水 (800+600=1400) - 总分红 (400+300=700) = 700，不重复记支出
    assert pd["channel_income_cents"] == 700

    assert _wallet_balance(client, admin_headers, "店长押金钱包") == (400, 0)
    assert client.get("/api/v1/reconcile", headers=admin_headers).json()["ok"] is True

    # 重复发薪被拦截
    assert _pay(client, admin_headers, [staff["id"]]).status_code == 400

    # 续接上次发薪锚点正常推进
    nw = client.get("/api/v1/salary/next-window", headers=admin_headers).json()
    assert nw["source"] == "last_paid"
    assert nw["anchor_end"] is not None

    # 场次记录中微信发薪店员的对应场次同样锁定不可撤回
    recs = client.get("/api/v1/records/sessions", headers=admin_headers).json()["items"]
    r_staff = next(r for r in recs if r["id"] == s_staff["id"])
    r_admin = next(r for r in recs if r["id"] == s_admin["id"])
    assert r_staff["voidable"] is False and r_staff["void_block_reason"] == "salary_paid"
    assert r_admin["voidable"] is False and r_admin["void_block_reason"] == "salary_paid"

    # 发薪记录查询：微信行 player 为 None、pay_method='wechat'、paid_by 正常
    sr = client.get("/api/v1/salary/records", headers=admin_headers).json()
    batch_row = next(item for item in sr["items"] if item["batch_id"] == batch_id)
    assert batch_row["paid_by"]["id"] == admin["id"]
    lines_by_uid = {line["user"]["id"]: line for line in batch_row["lines"]}
    assert lines_by_uid[staff["id"]]["pay_method"] == "wechat"
    assert lines_by_uid[staff["id"]]["player"] is None
    assert lines_by_uid[admin["id"]]["pay_method"] == "deposit"
    assert lines_by_uid[admin["id"]]["player"]["id"] == admin_wallet["id"]

    # 2. 整批撤销：押金退回 400，微信仅作废 300，频道收入同步作废
    vd = client.post(
        "/api/v1/salary/void",
        json={"batch_id": batch_id, "note": "撤回混合发薪"},
        headers=admin_headers,
    )
    assert vd.status_code == 201, vd.text
    vdj = vd.json()
    assert vdj["total_cents"] == 700
    assert vdj["refund_total_cents"] == 400
    assert vdj["wechat_voided_total_cents"] == 300
    assert _wallet_balance(client, admin_headers, "店长押金钱包") == (0, 0)
    assert client.get("/api/v1/reconcile", headers=admin_headers).json()["ok"] is True

    cf = client.get("/api/v1/channel-finance", headers=admin_headers).json()
    live_salary_entries = [
        e for e in cf["items"] if e["source"] == "salary" and not e["voided"]
    ]
    assert live_salary_entries == []

    # 3. 纯微信转账批次发放与撤销：无任何押金流水，paid_by 仍正确显示
    paid_wx = _pay(client, admin_headers, [staff["id"]], note="纯微信批次")
    assert paid_wx.status_code == 201, paid_wx.text
    wx_batch_id = paid_wx.json()["batch_id"]
    assert paid_wx.json()["deposit_total_cents"] == 0
    assert paid_wx.json()["wechat_total_cents"] == 300
    assert paid_wx.json()["lines"][0]["player_id"] is None
    assert paid_wx.json()["lines"][0]["ledger_entry_id"] is None

    sr_wx = client.get("/api/v1/salary/records", headers=admin_headers).json()
    wx_batch_row = next(item for item in sr_wx["items"] if item["batch_id"] == wx_batch_id)
    assert wx_batch_row["paid_by"]["id"] == admin["id"]

    vd_wx = client.post(
        "/api/v1/salary/void",
        json={"batch_id": wx_batch_id},
        headers=admin_headers,
    )
    assert vd_wx.status_code == 201
    assert vd_wx.json()["refund_total_cents"] == 0
    assert vd_wx.json()["wechat_voided_total_cents"] == 300
    assert client.get("/api/v1/reconcile", headers=admin_headers).json()["ok"] is True

    # 4. 可随时切换回押金账户
    staff_wallet = new_player(client, admin_headers, "员工切回钱包")
    rebind = client.post(
        "/api/v1/salary/bind",
        json={"user_id": staff["id"], "player_id": staff_wallet["id"], "pay_method": "deposit"},
        headers=admin_headers,
    )
    assert rebind.status_code == 200
    assert rebind.json()["salary_pay_method"] == "deposit"
    assert rebind.json()["salary_player_id"] == staff_wallet["id"]


def test_salary_quick_link_bootstrap_pay_reset_and_isolation(
    client, admin_headers, admin, staff, superadmin
) -> None:
    """微信免登快捷发薪链接：默认押金、快捷选/绑账户、权限隔离、免登 bootstrap + 发薪、重置作废与权限回收失效。"""
    # 1. 新建店员默认押金模式（deposit）
    new_staff = create_user_direct("default_dep_staff", "staff", merchant_id=admin["merchant_id"])
    a = new_player(client, admin_headers, "快捷客A")
    b = new_player(client, admin_headers, "快捷客B")
    create_session(client, staff["headers"], [a["id"], b["id"]], tea=400)
    create_session(client, new_staff["headers"], [a["id"], b["id"]], tea=300)

    w_staff = new_player(client, admin_headers, "快捷押金钱包")

    # 2. 权限校验：店员与无发薪权限管理员无权获取/重置快捷链接
    assert client.get("/api/v1/salary/quick-link", headers=staff["headers"]).status_code == 403
    no_pay_admin = client.post(
        "/api/v1/platform/merchants/1/users",
        json={
            "username": "nopay_boss",
            "password": "Password123!",
            "display_name": "普通管理",
            "role": "admin",
        },
        headers=superadmin["headers"],
    ).json()
    no_pay_tok = client.post(
        "/api/v1/auth/login",
        json={"username": "nopay_boss", "password": "Password123!"},
    ).json()["access_token"]
    assert (
        client.post(
            "/api/v1/salary/quick-link",
            json={"reset": False},
            headers={"Authorization": f"Bearer {no_pay_tok}"},
        ).status_code
        == 403
    )

    # 3. 管理员生成快捷链接，免 JWT 调 quick/players、quick/bind、bootstrap 与 pay
    gen = client.post("/api/v1/salary/quick-link", json={"reset": False}, headers=admin_headers)
    assert gen.status_code == 200, gen.text
    token1 = gen.json()["token"]
    assert token1

    # 无 token / 错 token 一律 401
    assert client.get("/api/v1/salary/quick/bootstrap").status_code == 401
    assert client.get("/api/v1/salary/quick/players").status_code == 401
    assert (
        client.get(
            "/api/v1/salary/quick/bootstrap",
            headers={"X-Salary-Token": "bad-token"},
        ).status_code
        == 401
    )

    # 验证新建账号默认押金
    boot0 = client.get(
        "/api/v1/salary/quick/bootstrap",
        params={"date_from": f"{TODAY}T00:00:00", "date_to": f"{TODAY}T23:59:59"},
        headers={"X-Salary-Token": token1},
    ).json()
    summary0 = {r["user"]["id"]: r for r in boot0["summary"]["rows"]}
    assert summary0[staff["id"]]["salary_pay_method"] == "deposit"
    assert summary0[new_staff["id"]]["salary_pay_method"] == "deposit"

    # 通过快捷链接搜索同店玩家并绑定到账账户（staff -> 押金钱包，new_staff -> 微信转账）
    q_players = client.get(
        "/api/v1/salary/quick/players",
        params={"keyword": "快捷押金钱包"},
        headers={"X-Salary-Token": token1},
    )
    assert q_players.status_code == 200, q_players.text
    assert any(p["id"] == w_staff["id"] for p in q_players.json())

    qb_dep = client.post(
        "/api/v1/salary/quick/bind",
        json={"user_id": staff["id"], "player_id": w_staff["id"], "pay_method": "deposit"},
        headers={"X-Salary-Token": token1},
    )
    assert qb_dep.status_code == 200, qb_dep.text
    assert qb_dep.json()["salary_player_id"] == w_staff["id"]
    assert qb_dep.json()["salary_pay_method"] == "deposit"

    qb_wx = client.post(
        "/api/v1/salary/quick/bind",
        json={"user_id": new_staff["id"], "player_id": None, "pay_method": "wechat"},
        headers={"X-Salary-Token": token1},
    )
    assert qb_wx.status_code == 200, qb_wx.text
    assert qb_wx.json()["salary_pay_method"] == "wechat"

    # 传入显式当天时段以验证完整流程（避免早间时间窗口差异）
    boot = client.get(
        "/api/v1/salary/quick/bootstrap",
        params={"date_from": f"{TODAY}T00:00:00", "date_to": f"{TODAY}T23:59:59"},
        headers={"X-Salary-Token": token1},
    )
    assert boot.status_code == 200, boot.text
    bj = boot.json()
    assert bj["shop_name"]
    assert bj["operator_name"]
    summary_by_uid = {r["user"]["id"]: r for r in bj["summary"]["rows"]}
    assert summary_by_uid[staff["id"]]["salary_pay_method"] == "deposit"
    assert summary_by_uid[new_staff["id"]]["salary_pay_method"] == "wechat"

    paid = client.post(
        "/api/v1/salary/quick/pay",
        json={
            "date_from": f"{TODAY}T00:00:00",
            "date_to": f"{TODAY}T23:59:59",
            "user_ids": [staff["id"], new_staff["id"]],
        },
        headers={"X-Salary-Token": token1},
    )
    assert paid.status_code == 201, paid.text
    pd = paid.json()
    assert pd["deposit_total_cents"] == 400
    assert pd["wechat_total_cents"] == 300
    assert pd["channel_income_cents"] == 700
    assert _wallet_balance(client, admin_headers, "快捷押金钱包") == (400, 0)
    assert client.get("/api/v1/reconcile", headers=admin_headers).json()["ok"] is True

    # 4. 重置快捷链接后旧 token 立即 401，新 token 可正常访问
    reset = client.post("/api/v1/salary/quick-link", json={"reset": True}, headers=admin_headers)
    assert reset.status_code == 200
    token2 = reset.json()["token"]
    assert token2 and token2 != token1
    assert (
        client.get(
            "/api/v1/salary/quick/bootstrap",
            headers={"X-Salary-Token": token1},
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/api/v1/salary/quick/bootstrap",
            headers={"X-Salary-Token": token2},
        ).status_code
        == 200
    )

    # 5. 超管收回 can_pay_salary 后原 token 同样立即失效
    revoke = client.patch(
        f"/api/v1/platform/users/{admin['id']}",
        json={"can_pay_salary": False},
        headers=superadmin["headers"],
    )
    assert revoke.status_code == 200
    assert (
        client.get(
            "/api/v1/salary/quick/bootstrap",
            headers={"X-Salary-Token": token2},
        ).status_code
        == 401
    )
    assert no_pay_admin["id"] > 0

"""玩家端幸运抽奖：空奖池初始态、资格计数（>6局且实扣茶水）、权重兜底、总库存与日限量、现金自动入账+记支出、看板差额排除、实物核销、多商家隔离。"""

from __future__ import annotations

from datetime import datetime, timedelta

from app.services import lottery as lottery_service
from app.timeutil import CN_TZ, now_cn
from tests.conftest import create_merchant_direct, create_user_direct
from tests.test_players import new_player
from tests.test_sessions import create_session


def _empty_slots() -> list[dict]:
    return [
        {
            "slot_index": i,
            "name": "",
            "prize_type": "empty",
            "amount_cents": 0,
            "weight": 0,
            "enabled": False,
            "stock_total": None,
            "daily_limit": None,
            "reset_stock_used": False,
        }
        for i in range(8)
    ]


def _enable_portal_and_login(client, admin_headers, player_id: int) -> dict[str, str]:
    assert (
        client.patch(
            "/api/v1/settings",
            json={"player_portal_enabled": True},
            headers=admin_headers,
        ).status_code
        == 200
    )
    cred = client.post(
        f"/api/v1/players/{player_id}/portal-credential",
        headers=admin_headers,
    )
    assert cred.status_code == 200
    tok = cred.json()["portal_token"]
    login = client.post("/api/v1/player-portal/login/token", json={"token": tok})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _today_slot_time(minute_offset: int) -> str:
    now = now_cn()
    base = datetime(now.year, now.month, now.day, 0, 1, 0, tzinfo=CN_TZ)
    dt = base + timedelta(minutes=minute_offset)
    if dt > now:
        dt = now - timedelta(minutes=max(1, minute_offset))
    return dt.isoformat(timespec="seconds")


def test_lottery_day_window_math() -> None:
    dt_late = datetime(2026, 12, 31, 2, 30, 0, tzinfo=CN_TZ)
    # 自然日重置 00:00
    assert lottery_service.lottery_day_for_dt(dt_late, 0) == "2026-12-31"
    assert lottery_service.day_window_bounds("2026-12-31", 0) == (
        "2026-12-31T00:00:00+08:00",
        "2026-12-31T23:59:59+08:00",
    )
    # 自定义 08:00 重置时凌晨 02:30 归入前一天
    assert lottery_service.lottery_day_for_dt(dt_late, 8) == "2026-12-30"
    assert lottery_service.day_window_bounds("2026-12-30", 8) == (
        "2026-12-30T08:00:00+08:00",
        "2026-12-31T07:59:59+08:00",
    )


def test_lottery_initial_empty_and_permissions(client, admin_headers, staff_headers) -> None:
    ov = client.get("/api/v1/lottery/overview", headers=staff_headers)
    assert ov.status_code == 200
    data = ov.json()
    assert data["config"]["enabled"] is False
    assert data["config"]["min_games"] == 7
    assert data["config"]["reset_hour"] == 0
    assert data["pool_exhausted"] is True
    assert len(data["prizes"]) == 8
    assert all(p["enabled"] is False and p["name"] == "" for p in data["prizes"])

    # 空奖池不允许开启活动
    bad_enable = client.put(
        "/api/v1/lottery/config",
        json={"enabled": True},
        headers=admin_headers,
    )
    assert bad_enable.status_code == 400

    # 店员不能改配置或奖池
    assert (
        client.put("/api/v1/lottery/config", json={"min_games": 5}, headers=staff_headers).status_code
        == 403
    )
    assert (
        client.put("/api/v1/lottery/prizes", json={"prizes": _empty_slots()}, headers=staff_headers).status_code
        == 403
    )


def test_lottery_eligibility_deposit_expense_and_summary_exclusion(
    client, admin_headers, staff_headers, superadmin
) -> None:
    gz = create_user_direct(
        "gz_lottery", role="admin", display_name="发薪专员", can_pay_salary=True
    )
    # 配置充值活动（满 10 送 5），验证抽奖自动加押金不触发赠金
    assert (
        client.post(
            "/api/v1/settings/recharge-campaigns",
            json={"threshold_cents": 1000, "bonus_cents": 500},
            headers=admin_headers,
        ).status_code
        == 201
    )

    p1 = new_player(client, admin_headers, "抽奖肝帝")
    p_free = new_player(client, admin_headers, "零元茶水")
    # 给 p1 先加 10 元赠金，验证用赠金抵扣茶水的正常局也计入当日局数
    assert (
        client.post(
            f"/api/v1/players/{p1['id']}/bonus",
            json={"amount_cents": 1000, "note": "测试赠金"},
            headers=admin_headers,
        ).status_code
        == 201
    )
    assert (
        client.patch(
            f"/api/v1/players/{p_free['id']}",
            json={"custom_tea_cents": 0},
            headers=admin_headers,
        ).status_code
        == 200
    )

    # 配置 8 格：格 1 为现金押金 ¥18（权重 100），其余未启用
    slots = _empty_slots()
    slots[0].update(
        {
            "name": "幸运押金红包",
            "prize_type": "deposit",
            "amount_cents": 1800,
            "weight": 100,
            "enabled": True,
            "stock_total": 10,
            "daily_limit": 5,
        }
    )
    save_res = client.put("/api/v1/lottery/prizes", json={"prizes": slots}, headers=admin_headers)
    assert save_res.status_code == 200
    assert save_res.json()["prizes"][0]["probability_percent"] == 100.0

    # 开启活动
    cfg_res = client.put(
        "/api/v1/lottery/config",
        json={"enabled": True, "min_games": 7, "reset_hour": 0, "reward_operator_id": gz["id"]},
        headers=admin_headers,
    )
    assert cfg_res.status_code == 200
    assert cfg_res.json()["enabled"] is True

    # 活动开启后不能把奖池全部清空
    assert (
        client.put("/api/v1/lottery/prizes", json={"prizes": _empty_slots()}, headers=admin_headers).status_code
        == 400
    )

    p1_headers = _enable_portal_and_login(client, admin_headers, p1["id"])
    p_free_headers = _enable_portal_and_login(client, admin_headers, p_free["id"])

    # 昨天的实扣茶水对局不跨天累加到今天
    yesterday_dt = (now_cn() - timedelta(days=1)).isoformat(timespec="seconds")
    create_session(
        client,
        staff_headers,
        [p1["id"]],
        tea_fee_cents=300,
        played_at=yesterday_dt,
    )
    st0 = client.get("/api/v1/player-portal/me/lottery", headers=p1_headers).json()
    assert st0["games_today"] == 0
    assert st0["remaining_draws"] == 0
    assert st0["can_draw"] is False
    assert client.post("/api/v1/player-portal/me/lottery/draw", headers=p1_headers).status_code == 400

    # 开 2 局实扣茶水对局 + 1 局后来撤回 + 1 局纯清包（不扣茶水）→ 当日有效局数应仍为 2
    for i in range(2):
        create_session(
            client,
            staff_headers,
            [p1["id"], p_free["id"]],
            tea_fee_cents=300,
            played_at=_today_slot_time(i + 1),
        )

    void_sess = create_session(
        client,
        staff_headers,
        [p1["id"]],
        tea_fee_cents=300,
        played_at=_today_slot_time(20),
    )
    assert (
        client.post(
            f"/api/v1/sessions/{void_sess['id']}/void",
            json={"note": "点错"},
            headers=admin_headers,
        ).status_code
        == 200
    )

    # 开启清包模式，再打 1 局 skip_tea=1 纯清包，不应计入抽奖局数
    assert (
        client.patch(
            "/api/v1/settings",
            json={"settle_mode_enabled": True, "settle_stake_cents": 3000},
            headers=admin_headers,
        ).status_code
        == 200
    )
    p2 = new_player(client, admin_headers, "纯清包对手")
    settle_res = client.post(
        "/api/v1/sessions/settle",
        json={
            "winner_ids": [p1["id"]],
            "loser_ids": [p2["id"]],
            "skip_tea": True,
            "played_at": _today_slot_time(25),
        },
        headers=staff_headers,
    )
    assert settle_res.status_code == 201

    # 校验：2 局实扣茶水 → 可抽 2 次；免茶水玩家仍为 0 次
    st2 = client.get("/api/v1/player-portal/me/lottery", headers=p1_headers).json()
    assert st2["games_today"] == 2
    assert st2["today_draws_count"] == 0
    assert st2["remaining_draws"] == 2
    assert st2["can_draw"] is True
    assert client.get("/api/v1/player-portal/me/lottery", headers=p_free_headers).json()["games_today"] == 0

    before_me = client.get("/api/v1/player-portal/me", headers=p1_headers).json()
    before_dep = before_me["deposit_cents"]
    before_bonus = before_me["bonus_cents"]

    # 连抽第 1 次与第 2 次（均成功，draw_seq 为 1 / 2）
    draw1 = client.post("/api/v1/player-portal/me/lottery/draw", headers=p1_headers)
    assert draw1.status_code == 200
    b1 = draw1.json()
    assert b1["draw"]["draw_seq"] == 1
    assert b1["draw"]["prize_name"] == "幸运押金红包"
    assert b1["draw"]["amount_cents"] == 1800
    assert b1["draw"]["status"] == "fulfilled"
    assert b1["status"]["remaining_draws"] == 1
    assert b1["status"]["can_draw"] is True

    draw2 = client.post("/api/v1/player-portal/me/lottery/draw", headers=p1_headers)
    assert draw2.status_code == 200
    body = draw2.json()
    assert body["draw"]["draw_seq"] == 2
    # 现金押金精确 +3600（两次），赠金不动（未触发充值活动）
    assert body["deposit_cents"] == before_dep + 3600
    assert body["bonus_cents"] == before_bonus
    assert body["status"]["today_draws_count"] == 2
    assert body["status"]["remaining_draws"] == 0
    assert body["status"]["has_drawn_today"] is True
    assert body["status"]["can_draw"] is False
    assert body["status"]["recent_winners"][0]["game_id"] == "抽奖肝帝"
    assert body["status"]["recent_winners"][0]["amount_cents"] == 1800
    assert "player_id" not in body["status"]["recent_winners"][0]
    assert "created_at" not in body["status"]["recent_winners"][0]
    assert "lottery_day" not in body["status"]["recent_winners"][0]

    # 第 3 次超过今日局数，被拒绝
    assert client.post("/api/v1/player-portal/me/lottery/draw", headers=p1_headers).status_code == 400

    # 设置每日上限 2，再打第 3 局 → 受上限拦住
    assert (
        client.put(
            "/api/v1/lottery/config",
            json={"max_draws_per_day": 2},
            headers=admin_headers,
        ).status_code
        == 200
    )
    create_session(
        client,
        staff_headers,
        [p1["id"]],
        tea_fee_cents=300,
        played_at=_today_slot_time(30),
    )
    st_cap = client.get("/api/v1/player-portal/me/lottery", headers=p1_headers).json()
    assert st_cap["games_today"] == 3
    assert st_cap["total_chances_today"] == 2
    assert st_cap["daily_cap_reached"] is True
    assert st_cap["can_draw"] is False
    assert client.post("/api/v1/player-portal/me/lottery/draw", headers=p1_headers).status_code == 400

    # 把上限改回 null（不限）→ 解锁第 3 次抽奖
    assert (
        client.put(
            "/api/v1/lottery/config",
            json={"max_draws_per_day": None},
            headers=admin_headers,
        ).status_code
        == 200
    )
    draw3 = client.post("/api/v1/player-portal/me/lottery/draw", headers=p1_headers)
    assert draw3.status_code == 200
    assert draw3.json()["draw"]["draw_seq"] == 3

    # 自动记 3 笔频道支出 ¥18
    cf = client.get("/api/v1/channel-finance", headers=admin_headers).json()
    lottery_expenses = [
        e
        for e in cf["items"]
        if e["kind"] == "expense" and e["amount_cents"] == 1800 and "幸运抽奖" in e["reason"]
    ]
    assert len(lottery_expenses) == 3

    # 看板操作人汇总应排除抽奖押金（add_deposit_cents 仍为 0）
    today_day = st2["lottery_day"]
    summ = client.get(
        "/api/v1/summary/operators",
        params={"date_from": today_day, "date_to": today_day},
        headers=admin_headers,
    ).json()
    assert summ["totals"]["add_deposit_cents"] == 0

    # 数据自检恒等式仍然通过
    rec = client.get("/api/v1/reconcile", headers=admin_headers).json()
    assert rec["ok"] is True


def test_lottery_custom_redeem_stock_fallback_and_visibility(
    client, admin_headers, staff_headers
) -> None:
    p1 = new_player(client, admin_headers, "奶茶锦鲤")
    p2 = new_player(client, admin_headers, "兜底体验官")
    p1_headers = _enable_portal_and_login(client, admin_headers, p1["id"])
    p2_headers = _enable_portal_and_login(client, admin_headers, p2["id"])

    slots = _empty_slots()
    # 格 1：实物奶茶（总库存 1，权重 100）
    slots[0].update(
        {
            "name": "奶茶一杯",
            "prize_type": "custom",
            "weight": 100,
            "enabled": True,
            "stock_total": 1,
            "daily_limit": 1,
        }
    )
    # 格 2：谢谢参与兜底（权重 0? 不允许 enabled 且权重=0，给权重 1；为了 100% 确定性先不启用，测售罄）
    assert client.put("/api/v1/lottery/prizes", json={"prizes": slots}, headers=admin_headers).status_code == 200
    assert (
        client.put(
            "/api/v1/lottery/config",
            json={"enabled": True, "min_games": 1, "show_probability": False, "show_winners": False},
            headers=admin_headers,
        ).status_code
        == 200
    )

    create_session(client, staff_headers, [p1["id"], p2["id"]], tea_fee_cents=300, played_at=_today_slot_time(5))

    # 隐藏概率与播报生效
    st1 = client.get("/api/v1/player-portal/me/lottery", headers=p1_headers).json()
    assert "probability_percent" not in st1["slots"][0]
    assert "remaining" not in st1["slots"][0]
    assert st1["recent_winners"] == []

    # p1 抽中唯一一杯奶茶（pending）
    d1 = client.post("/api/v1/player-portal/me/lottery/draw", headers=p1_headers).json()
    draw_id = d1["draw"]["id"]
    assert d1["draw"]["status"] == "pending"
    assert d1["draw"]["prize_name"] == "奶茶一杯"

    # 无兜底格且库存抽完 → p2 看到 pool_exhausted 且无法抽（不消耗次数）
    st2 = client.get("/api/v1/player-portal/me/lottery", headers=p2_headers).json()
    assert st2["pool_exhausted"] is True
    assert st2["can_draw"] is False
    assert client.post("/api/v1/player-portal/me/lottery/draw", headers=p2_headers).status_code == 400

    # 添加兜底「谢谢参与」格 → p2 可以抽并稳落到「谢谢参与」
    slots[0]["reset_stock_used"] = False
    slots[1].update({"name": "谢谢参与", "prize_type": "empty", "weight": 1, "enabled": True})
    assert client.put("/api/v1/lottery/prizes", json={"prizes": slots}, headers=admin_headers).status_code == 200
    d2 = client.post("/api/v1/player-portal/me/lottery/draw", headers=p2_headers).json()
    assert d2["draw"]["prize_name"] == "谢谢参与"
    assert d2["draw"]["prize_type"] == "empty"

    # 店员不可核销（403）
    assert (
        client.post(f"/api/v1/lottery/draws/{draw_id}/redeem", json={"cost_cents": 1500}, headers=staff_headers).status_code
        == 403
    )
    # 管理员核销并填成本 ¥15 → 自动记频道支出；重复核销被拦截
    rd = client.post(
        f"/api/v1/lottery/draws/{draw_id}/redeem",
        json={"cost_cents": 1500, "note": "已点外卖"},
        headers=admin_headers,
    )
    assert rd.status_code == 200
    assert rd.json()["status"] == "redeemed"
    assert rd.json()["cost_cents"] == 1500
    assert rd.json()["channel_entry_id"] is not None
    assert (
        client.post(f"/api/v1/lottery/draws/{draw_id}/redeem", json={"cost_cents": 0}, headers=admin_headers).status_code
        == 400
    )

    cf = client.get("/api/v1/channel-finance", headers=admin_headers).json()
    assert any(
        e["kind"] == "expense" and e["amount_cents"] == 1500 and "幸运抽奖核销" in e["reason"]
        for e in cf["items"]
    )

    # 重置已抽计数后奶茶恢复库存
    slots[0]["reset_stock_used"] = True
    reset_res = client.put("/api/v1/lottery/prizes", json={"prizes": slots}, headers=admin_headers).json()["prizes"]
    assert reset_res[0]["stock_used"] == 0
    assert reset_res[0]["total_remaining"] == 1
    assert reset_res[0]["daily_remaining"] == 0  # 今日限量 1 仍已用掉


def test_lottery_tenant_isolation_and_player_purge_guard(client, admin_headers, staff_headers, superadmin) -> None:
    other_merchant_id = create_merchant_direct("另一家店")
    other_admin = create_user_direct("other_boss", role="admin", merchant_id=other_merchant_id)
    other_headers = other_admin["headers"]

    p1 = new_player(client, admin_headers, "跨店测试玩家")
    p1_headers = _enable_portal_and_login(client, admin_headers, p1["id"])
    slots = _empty_slots()
    slots[0].update({"name": "徽章", "prize_type": "custom", "weight": 10, "enabled": True})
    assert client.put("/api/v1/lottery/prizes", json={"prizes": slots}, headers=admin_headers).status_code == 200
    assert client.put("/api/v1/lottery/config", json={"enabled": True, "min_games": 1}, headers=admin_headers).status_code == 200
    create_session(client, staff_headers, [p1["id"]], tea_fee_cents=300, played_at=_today_slot_time(5))
    draw_id = client.post("/api/v1/player-portal/me/lottery/draw", headers=p1_headers).json()["draw"]["id"]

    # 另一家店看不到该记录，核销返回 404
    assert client.get("/api/v1/lottery/draws", headers=other_headers).json()["total"] == 0
    assert (
        client.post(f"/api/v1/lottery/draws/{draw_id}/redeem", json={"cost_cents": 0}, headers=other_headers).status_code
        == 404
    )
    # 另一家店自己仍是未开启且空奖池
    assert client.get("/api/v1/lottery/overview", headers=other_headers).json()["config"]["enabled"] is False
    assert all(
        not p["enabled"] for p in client.get("/api/v1/lottery/overview", headers=other_headers).json()["prizes"]
    )

    # 清理另一家店也不报错（外键顺序完整）
    purge_res = client.post(
        f"/api/v1/platform/merchants/{other_merchant_id}/purge",
        json={"confirm_name": "另一家店"},
        headers=superadmin["headers"],
    )
    assert purge_res.status_code == 200


def test_lottery_manual_grants_fifo_cap_bypass_and_priority(
    client, admin_headers, staff_headers
) -> None:
    p1 = new_player(client, admin_headers, "获赠玩家")
    p1_headers = _enable_portal_and_login(client, admin_headers, p1["id"])
    slots = _empty_slots()
    slots[0].update({"name": "谢谢参与", "prize_type": "empty", "weight": 10, "enabled": True})
    assert client.put("/api/v1/lottery/prizes", json={"prizes": slots}, headers=admin_headers).status_code == 200
    # 设每日上限 1 局，测试手动赠送绕过上限
    assert (
        client.put(
            "/api/v1/lottery/config",
            json={"enabled": True, "max_draws_per_day": 1},
            headers=admin_headers,
        ).status_code
        == 200
    )

    # 店员不能手动赠送（403）
    assert (
        client.post(
            "/api/v1/lottery/grants",
            json={"player_id": p1["id"], "count": 2, "note": "店员误点"},
            headers=staff_headers,
        ).status_code
        == 403
    )

    # 管理员先赠 1 次，再赠 2 次（共 3 次长期有效）
    g1 = client.post(
        "/api/v1/lottery/grants",
        json={"player_id": p1["id"], "count": 1, "note": "第一笔"},
        headers=admin_headers,
    )
    assert g1.status_code == 201
    g2 = client.post(
        "/api/v1/lottery/grants",
        json={"player_id": p1["id"], "count": 2, "note": "第二笔"},
        headers=admin_headers,
    )
    assert g2.status_code == 201

    # 今日打 2 局（受上限 1 限制，game_remaining=1，bonus_remaining=3，总剩余=4）
    for i in range(2):
        create_session(client, staff_headers, [p1["id"]], tea_fee_cents=300, played_at=_today_slot_time(i + 1))

    st = client.get("/api/v1/player-portal/me/lottery", headers=p1_headers).json()
    assert st["game_remaining_draws"] == 1
    assert st["bonus_draws_remaining"] == 3
    assert st["remaining_draws"] == 4
    assert st["daily_cap_reached"] is False
    assert st["can_draw"] is True

    # 第 1 抽：优先扣今日对局次数（source=game），赠送次数 3 保持不动
    d1 = client.post("/api/v1/player-portal/me/lottery/draw", headers=p1_headers).json()
    assert d1["draw"]["source"] == "game"
    assert d1["draw"]["draw_seq"] == 1
    assert d1["status"]["game_remaining_draws"] == 0
    assert d1["status"]["bonus_draws_remaining"] == 3
    assert d1["status"]["daily_cap_reached"] is False

    # 第 2 抽：绕过每日上限 1，按 FIFO 消耗第一笔赠次（source=grant）
    d2 = client.post("/api/v1/player-portal/me/lottery/draw", headers=p1_headers).json()
    assert d2["draw"]["source"] == "grant"
    assert d2["draw"]["draw_seq"] == 2
    assert d2["status"]["bonus_draws_remaining"] == 2

    # 第 3 抽：消耗第二笔赠次
    d3 = client.post("/api/v1/player-portal/me/lottery/draw", headers=p1_headers).json()
    assert d3["draw"]["source"] == "grant"
    assert d3["status"]["bonus_draws_remaining"] == 1

    # 校验 FIFO 使用计数与总览待抽数
    grants = client.get("/api/v1/lottery/grants", headers=staff_headers).json()["items"]
    by_note = {g["note"]: g for g in grants}
    assert (by_note["第一笔"]["used_count"], by_note["第一笔"]["remaining_count"]) == (1, 0)
    assert (by_note["第二笔"]["used_count"], by_note["第二笔"]["remaining_count"]) == (1, 1)
    ov = client.get("/api/v1/lottery/overview", headers=admin_headers).json()
    assert ov["stats"]["bonus_draws_remaining_total"] == 1

    # 抽光最后 1 次后应提示已达上限且不可再抽
    d4 = client.post("/api/v1/player-portal/me/lottery/draw", headers=p1_headers).json()
    assert d4["draw"]["source"] == "grant"
    assert d4["status"]["bonus_draws_remaining"] == 0
    assert d4["status"]["remaining_draws"] == 0
    assert d4["status"]["daily_cap_reached"] is True
    assert client.post("/api/v1/player-portal/me/lottery/draw", headers=p1_headers).status_code == 400
    # 近期播报不展示谢谢参与，但个人记录完整保留（含时间与抽奖日）
    assert d4["status"]["recent_winners"] == []
    assert len(d4["status"]["my_draws"]) == 4
    assert d4["status"]["my_draws"][0]["created_at"]
    assert d4["status"]["my_draws"][0]["lottery_day"]

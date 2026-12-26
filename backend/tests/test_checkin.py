"""频道签到活动：自然日连续打卡、10天送28/20天送38、满20天次日循环、断签重置、自动加押金+频道支出、看板差额隔离。"""

from __future__ import annotations

from datetime import date, timedelta

from app.services import checkin as checkin_service
from tests.conftest import create_merchant_direct, create_user_direct
from tests.test_players import new_player
from tests.test_sessions import create_session


def test_streak_timeline_cycle_and_break_math() -> None:
    base = date(2026, 12, 1)
    # 连续 22 天：第 10 天、第 20 天同属第一轮；第 21 天自动开新一轮第 1 天，第 22 天第 2 天
    days_22 = [(base + timedelta(days=i)).isoformat() for i in range(22)]
    tl = checkin_service.compute_streak_timeline(days_22, 20)
    assert tl[9] == ("2026-12-10", "2026-12-01", 10)
    assert tl[19] == ("2026-12-20", "2026-12-01", 20)
    assert tl[20] == ("2026-12-21", "2026-12-21", 1)
    assert tl[21] == ("2026-12-22", "2026-12-21", 2)

    # 中途断签：缺 12-05 -> 12-06 重新从第 1 天开始
    broken = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-06", "2026-12-07"]
    tl2 = checkin_service.compute_streak_timeline(broken, 20)
    assert tl2[3] == ("2026-12-04", "2026-12-01", 4)
    assert tl2[4] == ("2026-12-06", "2026-12-06", 1)
    assert tl2[5] == ("2026-12-07", "2026-12-06", 2)


def test_checkin_auto_rewards_channel_expense_and_dashboard_exclusion(
    client, admin_headers, staff_headers, superadmin
) -> None:
    # 创建专用发工资号 gz，用于签到自动加押金与记频道支出
    gz = create_user_direct(
        "gz_checkin",
        role="admin",
        display_name="发薪专员",
        can_pay_salary=True,
    )

    # 配置一个充值活动（满 20 送 10），验证签到发奖不触发充值活动赠金
    assert (
        client.post(
            "/api/v1/settings/recharge-campaigns",
            json={"threshold_cents": 2000, "bonus_cents": 1000},
            headers=admin_headers,
        ).status_code
        == 201
    )

    # 店员不可改签到配置（403）
    assert (
        client.put(
            "/api/v1/checkin/config",
            json={"enabled": True},
            headers=staff_headers,
        ).status_code
        == 403
    )

    start_day = date(2026, 12, 1)
    # 管理员开启活动，指定 gz 为发奖账号，默认 10天2800 / 20天3800（取消全局开始日，按个人报名日起算）
    cfg = client.put(
        "/api/v1/checkin/config",
        json={
            "enabled": True,
            "reward_operator_id": gz["id"],
            "milestones": [
                {"days": 10, "reward_cents": 2800},
                {"days": 20, "reward_cents": 3800},
            ],
        },
        headers=admin_headers,
    )
    assert cfg.status_code == 200
    assert cfg.json()["enabled"] is True

    p_main = new_player(client, admin_headers, "勤奋打卡王")
    p_free = new_player(client, admin_headers, "零元茶水号")
    p_unenrolled = new_player(client, admin_headers, "未报名路人")
    # 给 p_free 设 0 元专属茶水，不应触发打卡
    assert (
        client.patch(
            f"/api/v1/players/{p_free['id']}",
            json={"custom_tea_cents": 0},
            headers=admin_headers,
        ).status_code
        == 200
    )

    # 专属茶水（含 0 元专属茶水）不允许打上「参与签到」标记；p_unenrolled 不打标记
    enroll_res = client.patch(
        f"/api/v1/players/{p_main['id']}",
        json={"checkin_enrolled": True},
        headers=staff_headers,
    )
    assert enroll_res.status_code == 200
    assert enroll_res.json()["checkin_enrolled"] is True
    assert enroll_res.json()["checkin_enrolled_on"]
    assert (
        client.patch(
            f"/api/v1/players/{p_free['id']}",
            json={"checkin_enrolled": True},
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 玩家库支持筛选仅看已报名签到
    enrolled_list = client.get(
        "/api/v1/players",
        params={"checkin_enrolled": "true"},
        headers=staff_headers,
    ).json()
    assert {item["id"] for item in enrolled_list["items"]} == {p_main["id"]}

    # 为测试连续 30 天跨天打卡，把已报名玩家的 checkin_enrolled_on 设为 2026-12-01
    from app import db as dbmod
    from app.models import Player

    with dbmod.write_session() as s:
        pl = s.get(Player, p_main["id"])
        assert pl is not None
        pl.checkin_enrolled_on = start_day.isoformat()
        s.commit()

    # 先给 p_main 充 10000 分现金押金（由 staff 操作，会触发满20送10赠金 1000）
    assert (
        client.post(
            f"/api/v1/players/{p_main['id']}/deposits",
            json={"amount_cents": 10000, "note": "初始押金"},
            headers=staff_headers,
        ).status_code
        == 201
    )

    # 连续开局 10 天（12-01 ~ 12-10），每天茶水 200 分（p_unenrolled 也一起打但未报名，不发奖）
    last_sess_id = None
    for idx in range(10):
        day_str = (start_day + timedelta(days=idx)).isoformat()
        res = create_session(
            client,
            staff_headers,
            [p_main["id"], p_free["id"], p_unenrolled["id"]],
            tea=200,
            played_at=f"{day_str}T15:00:00+08:00",
        )
        last_sess_id = res["id"]
        if idx < 9:
            assert res["checkin_rewards"] == []
        else:
            # 第 10 天达标，仅 p_main 获奖 2800（p_free 茶水为 0、p_unenrolled 未报名均不算）
            assert len(res["checkin_rewards"]) == 1
            assert res["checkin_rewards"][0]["player_id"] == p_main["id"]
            assert res["checkin_rewards"][0]["milestone_days"] == 10
            assert res["checkin_rewards"][0]["reward_cents"] == 2800

    # 第 10 天同一天再打一局：不会重复发奖
    res_dup = create_session(
        client,
        staff_headers,
        [p_main["id"]],
        tea=200,
        played_at="2026-12-10T20:00:00+08:00",
    )
    assert res_dup["checkin_rewards"] == []

    # 校验玩家押金：初始 10000 现金 + 1000 赠金；11 局共扣 2200（先扣 1000 赠金再扣 1200 现金 => 现金 8800）；
    # 加上签到奖励 2800 现金（且未触发充值活动赠金，赠金仍为 0） => 现金 11600, 赠金 0
    pm = client.get(f"/api/v1/players/{p_main['id']}", headers=admin_headers).json()
    assert pm["deposit_cents"] == 11600
    assert pm["bonus_cents"] == 0

    # 校验频道收支自动记了一笔 ¥28 支出，登记人为 gz
    cf = client.get(
        "/api/v1/channel-finance",
        params={"date_from": "2026-12-01", "date_to": "2026-12-31"},
        headers=admin_headers,
    ).json()
    assert cf["total"] == 1
    assert cf["items"][0]["kind"] == "expense"
    assert cf["items"][0]["amount_cents"] == 2800
    assert cf["items"][0]["recorder"]["id"] == gz["id"]
    assert "连续10天" in cf["items"][0]["reason"]

    # 校验看板汇总：gz 的收押金和现金差额必须为 0（排除签到自动发奖流水）
    summary = client.get(
        "/api/v1/summary/operators",
        params={"date_from": "2026-12-01", "date_to": "2026-12-31"},
        headers=admin_headers,
    ).json()
    by_uid = {row["user"]["id"]: row for row in summary["rows"]}
    assert by_uid[gz["id"]]["add_deposit_cents"] == 0
    assert by_uid[gz["id"]]["cash_diff_cents"] == 0

    # 撤回第 10 天首局（不卡死、不扣回奖励），同轮不会重发
    assert (
        client.post(
            f"/api/v1/sessions/{last_sess_id}/void",
            json={"note": "测试撤回"},
            headers=admin_headers,
        ).status_code
        == 200
    )

    # 继续连续打卡到第 20 天（12-11 ~ 12-20）-> 第 20 天再送 3800
    for idx in range(10, 20):
        day_str = (start_day + timedelta(days=idx)).isoformat()
        res = create_session(
            client,
            staff_headers,
            [p_main["id"]],
            tea=200,
            played_at=f"{day_str}T15:00:00+08:00",
        )
        if idx == 19:
            assert len(res["checkin_rewards"]) == 1
            assert res["checkin_rewards"][0]["milestone_days"] == 20
            assert res["checkin_rewards"][0]["reward_cents"] == 3800

    # 第 21 天 ~ 第 30 天（12-21 ~ 12-30）-> 新一轮第 10 天（12-30）再次自动送 2800！
    for idx in range(20, 30):
        day_str = (start_day + timedelta(days=idx)).isoformat()
        res = create_session(
            client,
            staff_headers,
            [p_main["id"]],
            tea=200,
            played_at=f"{day_str}T15:00:00+08:00",
        )
        if idx == 29:
            assert len(res["checkin_rewards"]) == 1
            assert res["checkin_rewards"][0]["milestone_days"] == 10
            assert res["checkin_rewards"][0]["cycle_start_date"] == "2026-12-21"
            assert res["checkin_rewards"][0]["reward_cents"] == 2800

    # 奖励历史共 3 条（2800 + 3800 + 2800 = 9400），且支持按达标日期筛选群播报
    rewards = client.get("/api/v1/checkin/rewards", headers=admin_headers).json()
    assert rewards["total"] == 3
    day10_rewards = client.get(
        "/api/v1/checkin/rewards",
        params={"achieved_on": "2026-12-10"},
        headers=staff_headers,
    ).json()
    assert day10_rewards["total"] == 1
    assert day10_rewards["items"][0]["milestone_days"] == 10

    overview = client.get("/api/v1/checkin/overview", headers=staff_headers).json()
    assert overview["stats"]["enrolled_count"] == 1
    assert overview["stats"]["total_reward_count"] == 3
    assert overview["stats"]["total_reward_cents"] == 9400
    assert {r["player_id"] for r in overview["leaderboard"]} == {p_main["id"]}

    # 玩家端：已报名玩家可查进度与 3 条领奖记录；未报名玩家返回 enrolled=False 引流态
    assert (
        client.patch(
            "/api/v1/settings",
            json={"player_portal_enabled": True},
            headers=admin_headers,
        ).status_code
        == 200
    )
    cred = client.post(
        f"/api/v1/players/{p_main['id']}/portal-credential", headers=admin_headers
    ).json()
    ptok = client.post(
        "/api/v1/player-portal/login/token", json={"token": cred["portal_token"]}
    ).json()["access_token"]
    p_checkin = client.get(
        "/api/v1/player-portal/me/checkin",
        headers={"Authorization": f"Bearer {ptok}"},
    ).json()
    assert p_checkin["enabled"] is True
    assert p_checkin["enrolled"] is True
    assert len(p_checkin["rewards"]) == 3

    cred_un = client.post(
        f"/api/v1/players/{p_unenrolled['id']}/portal-credential", headers=admin_headers
    ).json()
    ptok_un = client.post(
        "/api/v1/player-portal/login/token", json={"token": cred_un["portal_token"]}
    ).json()["access_token"]
    p_un_checkin = client.get(
        "/api/v1/player-portal/me/checkin",
        headers={"Authorization": f"Bearer {ptok_un}"},
    ).json()
    assert p_un_checkin["enabled"] is True
    assert p_un_checkin["enrolled"] is False

    # 商家隔离 & 清空商家数据时同步清理签到表
    m2_id = create_merchant_direct("签到二店")
    m2_admin = create_user_direct("ck_boss2", role="admin", display_name="二店长", merchant_id=m2_id)
    assert (
        client.get("/api/v1/checkin/overview", headers=m2_admin["headers"]).json()[
            "stats"
        ]["total_reward_count"]
        == 0
    )
    assert (
        client.post(
            f"/api/v1/platform/merchants/{m2_id}/purge",
            json={"confirm_name": "签到二店", "note": "清"},
            headers=superadmin["headers"],
        ).status_code
        == 200
    )


def test_checkin_excludes_custom_tea_and_tea_free_players(client, admin_headers) -> None:
    """专属茶水玩家与免茶水名单玩家不得参与频道签到（报名拦截、设专属自动退签、进度榜/开局/玩家端全面排除）。"""
    gz = create_user_direct("gz_exclude", role="admin", can_pay_salary=True)
    assert (
        client.patch(
            "/api/v1/settings",
            json={"player_portal_enabled": True},
            headers=admin_headers,
        ).status_code
        == 200
    )
    assert (
        client.put(
            "/api/v1/checkin/config",
            json={
                "enabled": True,
                "reward_operator_id": gz["id"],
                "milestones": [{"days": 1, "reward_cents": 1000}],
            },
            headers=admin_headers,
        ).status_code
        == 200
    )

    def _make_deposited(game_id: str) -> dict:
        p = new_player(client, admin_headers, game_id)
        assert (
            client.post(
                f"/api/v1/players/{p['id']}/deposits",
                json={"amount_cents": 5000, "note": "押金"},
                headers=admin_headers,
            ).status_code
            == 201
        )
        return p

    p_custom = _make_deposited("专属拒签#1001")
    p_exempt = _make_deposited("免茶拒签#1002")
    p_later_custom = _make_deposited("后设专属#1003")
    p_later_exempt = _make_deposited("后加免茶#1004")

    # 1. 已设专属茶水的玩家不能打上签到标记
    assert (
        client.patch(
            f"/api/v1/players/{p_custom['id']}",
            json={"custom_tea_cents": 100},
            headers=admin_headers,
        ).status_code
        == 200
    )
    r_custom_enroll = client.patch(
        f"/api/v1/players/{p_custom['id']}",
        json={"checkin_enrolled": True},
        headers=admin_headers,
    )
    assert r_custom_enroll.status_code == 400
    assert "专属茶水" in r_custom_enroll.json()["detail"]

    # 2. 已在免茶水名单的玩家不能打上签到标记
    lists = client.get("/api/v1/tools/name-lists", headers=admin_headers).json()["lists"]
    exempt_list = next(item for item in lists if item["name"] == "免茶水")
    assert (
        client.post(
            f"/api/v1/tools/name-lists/{exempt_list['id']}/items",
            json={"content": p_exempt["game_id"]},
            headers=admin_headers,
        ).status_code
        == 201
    )
    r_exempt_enroll = client.patch(
        f"/api/v1/players/{p_exempt['id']}",
        json={"checkin_enrolled": True},
        headers=admin_headers,
    )
    assert r_exempt_enroll.status_code == 400
    assert "免茶水" in r_exempt_enroll.json()["detail"]

    # 3. 已报名普通玩家被设为专属茶水：自动取消签到资格、不发奖、移出榜单、玩家端隐藏签到入口
    assert (
        client.patch(
            f"/api/v1/players/{p_later_custom['id']}",
            json={"checkin_enrolled": True},
            headers=admin_headers,
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/players/{p_later_exempt['id']}",
            json={"checkin_enrolled": True},
            headers=admin_headers,
        ).status_code
        == 200
    )

    upd_custom = client.patch(
        f"/api/v1/players/{p_later_custom['id']}",
        json={"custom_tea_cents": 100},
        headers=admin_headers,
    )
    assert upd_custom.status_code == 200
    assert upd_custom.json()["checkin_enrolled"] is False
    assert upd_custom.json()["checkin_enrolled_on"] is None

    # 4. 已报名普通玩家后续被加入免茶水名单：进度榜/开局/玩家端均自动屏蔽
    assert (
        client.post(
            f"/api/v1/tools/name-lists/{exempt_list['id']}/items",
            json={"content": p_later_exempt["game_id"]},
            headers=admin_headers,
        ).status_code
        == 201
    )

    sess_res = create_session(
        client,
        admin_headers,
        [p_custom["id"], p_later_custom["id"], p_later_exempt["id"]],
        tea=200,
    )
    assert sess_res["checkin_rewards"] == []

    overview = client.get("/api/v1/checkin/overview", headers=admin_headers).json()
    assert overview["stats"]["enrolled_count"] == 0
    assert overview["leaderboard"] == []

    for pid in (p_custom["id"], p_exempt["id"], p_later_custom["id"], p_later_exempt["id"]):
        cred = client.post(
            f"/api/v1/players/{pid}/portal-credential", headers=admin_headers
        ).json()
        ptok = client.post(
            "/api/v1/player-portal/login/token", json={"token": cred["portal_token"]}
        ).json()["access_token"]
        st = client.get(
            "/api/v1/player-portal/me/checkin",
            headers={"Authorization": f"Bearer {ptok}"},
        ).json()
        assert st == {"enabled": False}


def test_public_checkin_rewards_endpoint_and_privacy(
    client, admin_headers, monkeypatch
) -> None:
    from app.config import settings

    # 未知商家返回 404
    monkeypatch.setattr(settings, "public_roster_merchant_name", "不存在的门店")
    assert client.get("/api/v1/public/checkin-rewards").status_code == 404

    # 切回测试默认商家（极光电竞 / 商家列表首条）
    me = client.get("/api/v1/auth/me", headers=admin_headers).json()
    merchant_name = me["merchant"]["name"]
    monkeypatch.setattr(settings, "public_roster_merchant_name", merchant_name)

    # 初始为空，免登录可读
    r0 = client.get("/api/v1/public/checkin-rewards")
    assert r0.status_code == 200
    d0 = r0.json()
    assert d0["merchant_name"] == merchant_name
    assert d0["total_count"] == 0
    assert d0["total_reward_cents"] == 0
    assert d0["items"] == []

    # 配置签到并制造 1 条真实发奖记录
    gz = create_user_direct(
        "gz_pub_ck",
        role="admin",
        display_name="公开测试发薪",
        can_pay_salary=True,
    )
    assert (
        client.put(
            "/api/v1/checkin/config",
            json={
                "enabled": True,
                "reward_operator_id": gz["id"],
                "milestones": [
                    {"days": 2, "reward_cents": 2800},
                ],
            },
            headers=admin_headers,
        ).status_code
        == 200
    )
    p = new_player(client, admin_headers, "榜一打卡王")
    assert (
        client.patch(
            f"/api/v1/players/{p['id']}",
            json={"checkin_enrolled": True},
            headers=admin_headers,
        ).status_code
        == 200
    )

    from app import db as dbmod
    from app.models import Player

    with dbmod.write_session() as s:
        pl = s.get(Player, p["id"])
        assert pl is not None
        pl.checkin_enrolled_on = "2026-12-01"
        s.commit()

    create_session(client, admin_headers, [p["id"]], tea=200, played_at="2026-12-01T12:00:00")
    s2 = create_session(client, admin_headers, [p["id"]], tea=200, played_at="2026-12-02T12:00:00")
    assert len(s2["checkin_rewards"]) == 1

    # 免登录读取公开领奖名单，确认仅暴露脱敏字段
    r1 = client.get("/api/v1/public/checkin-rewards")
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["total_count"] == 1
    assert d1["total_reward_cents"] == 2800
    assert len(d1["items"]) == 1
    row = d1["items"][0]
    assert row == {
        "game_id": "榜一打卡王",
        "milestone_days": 2,
        "reward_cents": 2800,
        "achieved_on": "2026-12-02",
    }
    for forbidden in (
        "player_id",
        "operator",
        "operator_id",
        "ledger_entry_id",
        "channel_entry_id",
        "trigger_session_id",
    ):
        assert forbidden not in row


def test_manual_checkin_union_reward_permissions_and_isolation(
    client, admin_headers, staff_headers, admin_b_headers
) -> None:
    from datetime import timedelta

    from app import db as dbmod
    from app.models import Player
    from app.timeutil import now_cn

    gz = create_user_direct(
        "gz_manual_ck",
        role="admin",
        display_name="手动补卡发薪",
        can_pay_salary=True,
    )
    assert (
        client.put(
            "/api/v1/checkin/config",
            json={
                "enabled": True,
                "reward_operator_id": gz["id"],
                "milestones": [{"days": 2, "reward_cents": 2800}],
            },
            headers=admin_headers,
        ).status_code
        == 200
    )

    p = new_player(client, admin_headers, "换号打卡王")
    assert (
        client.patch(
            f"/api/v1/players/{p['id']}",
            json={"checkin_enrolled": True},
            headers=admin_headers,
        ).status_code
        == 200
    )

    today = now_cn().date()
    yesterday = (today - timedelta(days=1)).isoformat()
    tomorrow = (today + timedelta(days=1)).isoformat()
    today_str = today.isoformat()
    before_enroll = (today - timedelta(days=3)).isoformat()
    enrolled_day = (today - timedelta(days=2)).isoformat()

    with dbmod.write_session() as s:
        pl = s.get(Player, p["id"])
        assert pl is not None
        pl.checkin_enrolled_on = enrolled_day
        s.commit()

    # 店员不可手动打卡
    assert (
        client.post(
            "/api/v1/checkin/manual",
            json={"player_id": p["id"], "checked_on": today_str},
            headers=staff_headers,
        ).status_code
        == 403
    )

    # 跨商家 404
    assert (
        client.post(
            "/api/v1/checkin/manual",
            json={"player_id": p["id"], "checked_on": today_str},
            headers=admin_b_headers,
        ).status_code
        == 404
    )

    # 拒绝未来日期与早于报名日
    assert (
        client.post(
            "/api/v1/checkin/manual",
            json={"player_id": p["id"], "checked_on": tomorrow},
            headers=admin_headers,
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/checkin/manual",
            json={"player_id": p["id"], "checked_on": before_enroll},
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 昨天先正常扣茶水打 1 局
    create_session(
        client, admin_headers, [p["id"]], tea=200, played_at=f"{yesterday}T20:00:00"
    )
    # 昨天重复手动补卡被拒
    assert (
        client.post(
            "/api/v1/checkin/manual",
            json={"player_id": p["id"], "checked_on": yesterday},
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 今天管理员手动打卡（换号来玩）→ 与昨天衔接为连续 2 天，自动发奖 ¥28
    m_res = client.post(
        "/api/v1/checkin/manual",
        json={"player_id": p["id"], "checked_on": today_str, "note": "换号来玩"},
        headers=admin_headers,
    )
    assert m_res.status_code == 200, m_res.text
    md = m_res.json()
    assert md["checked_in_today"] is True
    assert md["current_streak"] == 2
    assert md["total_checkin_days"] == 2
    assert len(md["granted_rewards"]) == 1
    assert md["granted_rewards"][0]["reward_cents"] == 2800

    # 再次手动打卡同一天被拒
    assert (
        client.post(
            "/api/v1/checkin/manual",
            json={"player_id": p["id"], "checked_on": today_str},
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 总览、奖励历史与玩家端均能同步看到
    ov = client.get("/api/v1/checkin/overview", headers=admin_headers).json()
    row = next(r for r in ov["leaderboard"] if r["player_id"] == p["id"])
    assert row["checked_in_today"] is True
    assert row["current_streak"] == 2
    assert row["total_checkin_days"] == 2
    assert ov["stats"]["total_reward_cents"] == 2800

    rewards = client.get("/api/v1/checkin/rewards", headers=admin_headers).json()
    assert rewards["total"] == 1
    assert rewards["items"][0]["trigger_session_id"] is None

    # 确认加押金已入账且不污染玩家对局数
    pl_after = client.get(f"/api/v1/players/{p['id']}", headers=admin_headers).json()
    assert pl_after["games_played"] == 1
    assert pl_after["deposit_cents"] == 2600  # 初始 0 - 茶水 200 + 奖励 2800

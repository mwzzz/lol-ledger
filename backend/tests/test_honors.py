"""荣誉榜：动态积分回放、5 档马匹定级、定级场次、skip_tea 纳入、发包/撤回/黑名单/删除排除、周期与玩家端/公开接口隔离。"""

from __future__ import annotations

from tests.conftest import create_merchant_direct, create_user_direct
from tests.test_players import new_player
from tests.test_sessions import create_session
from tests.test_settle import _create_10_players, _enable_settle


def _settle(
    client,
    headers,
    winner_ids: list[int],
    loser_ids: list[int],
    *,
    tea_only_ids: list[int] | None = None,
    skip_tea: bool = False,
    played_at: str,
) -> dict:
    payload: dict = {
        "winner_ids": winner_ids,
        "loser_ids": loser_ids,
        "played_at": played_at,
        "skip_tea": skip_tea,
    }
    if tea_only_ids:
        payload["tea_only_ids"] = tea_only_ids
    res = client.post("/api/v1/sessions/settle", json=payload, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()


def test_honors_config_validation_and_permissions(
    client, admin_headers, staff_headers
) -> None:
    # 店员可读总览，不可改配置
    assert client.get("/api/v1/honors/overview", headers=staff_headers).status_code == 200
    assert (
        client.put(
            "/api/v1/honors/config",
            json={"enabled": True},
            headers=staff_headers,
        ).status_code
        == 403
    )

    # 非递减阈值被拒绝
    bad_tier = client.put(
        "/api/v1/honors/config",
        json={"unicorn_min": 1000, "top_min": 1100},
        headers=admin_headers,
    )
    assert bad_tier.status_code == 400

    # 保底分高于初始分被拒绝
    bad_floor = client.put(
        "/api/v1/honors/config",
        json={"base_score": 1000, "floor_enabled": True, "min_score": 1200},
        headers=admin_headers,
    )
    assert bad_floor.status_code == 400

    # 非法日期被拒绝
    bad_date = client.put(
        "/api/v1/honors/config",
        json={"season_start_date": "2026-13-45"},
        headers=admin_headers,
    )
    assert bad_date.status_code == 400

    # 正常保存自定义名称与阈值
    ok = client.put(
        "/api/v1/honors/config",
        json={
            "enabled": True,
            "public_enabled": True,
            "score_name": "极光分",
            "base_score": 1000,
            "win_delta": 25,
            "loss_delta": 20,
            "floor_enabled": True,
            "min_score": 960,
            "min_games": 3,
            "unicorn_min": 1060,
            "top_min": 1020,
            "middle_min": 990,
            "low_min": 970,
        },
        headers=admin_headers,
    )
    assert ok.status_code == 200
    cfg = ok.json()
    assert cfg["enabled"] is True
    assert cfg["public_enabled"] is True
    assert cfg["score_name"] == "极光分"
    assert cfg["min_games"] == 3


def test_honors_replay_tiers_void_skip_tea_tea_only_and_filters(
    client, admin_headers, staff_headers
) -> None:
    _enable_settle(client, admin_headers)
    # 设一个便于覆盖所有 5 档和保底分的配置
    cfg_res = client.put(
        "/api/v1/honors/config",
        json={
            "enabled": True,
            "public_enabled": True,
            "score_name": "极光战力分",
            "base_score": 1000,
            "win_delta": 25,
            "loss_delta": 20,
            "floor_enabled": True,
            "min_score": 950,
            "min_games": 3,
            "unicorn_min": 1060,
            "top_min": 1020,
            "middle_min": 990,
            "low_min": 970,
        },
        headers=admin_headers,
    )
    assert cfg_res.status_code == 200

    players = _create_10_players(client, admin_headers, prefix="荣誉选手")
    ids = [p["id"] for p in players]

    # 1) 普通开局（无胜负）：不计入
    create_session(
        client,
        admin_headers,
        [ids[0], ids[1]],
        tea=300,
        played_at="2026-12-01T12:00:00",
    )

    # 2) 满 10 人混打局：前 4 赢，后 4 输，ids[4]/ids[5] 发包（只扣茶水，无胜负）
    _settle(
        client,
        admin_headers,
        ids[0:4],
        ids[6:10],
        tea_only_ids=[ids[4], ids[5]],
        played_at="2026-12-02T14:00:00",
    )
    # 3) 常规 5V5：前 5 赢，后 5 输
    _settle(
        client,
        admin_headers,
        ids[0:5],
        ids[5:10],
        played_at="2026-12-03T14:00:00",
    )
    # 4) 纯清包 skip_tea=True（仅 1V1 测试纳入）：ids[0] 赢，ids[9] 输
    s_skip = _settle(
        client,
        admin_headers,
        [ids[0]],
        [ids[9]],
        skip_tea=True,
        played_at="2026-12-04T14:00:00",
    )
    # 5) 撤回一局（满 10 人）：后 5 赢，前 5 输 —— 撤回后不应计入
    s_void = _settle(
        client,
        admin_headers,
        ids[5:10],
        ids[0:5],
        played_at="2026-12-05T14:00:00",
    )
    assert (
        client.post(
            f"/api/v1/sessions/{s_void['id']}/void",
            json={"note": "录入错误撤回"},
            headers=admin_headers,
        ).status_code
        == 200
    )

    # 校验总览（此时 s_skip 计入、s_void 已撤回、ids[4] 仅 1 局有效胜负在定级中、ids[5] 仅 1 局在定级中）
    ov = client.get("/api/v1/honors/overview", headers=staff_headers).json()
    assert ov["config"]["score_name"] == "极光战力分"
    assert ov["total_sessions"] == 3

    by_id = {item["player_id"]: item for item in ov["items"]}
    unranked_by_id = {item["player_id"]: item for item in ov["unranked_items"]}

    # ids[0]：3 胜 0 负 -> 1000 + 75 = 1075（独角马 ≥ 1060），排名第 1
    p0 = by_id[ids[0]]
    assert p0["rank"] == 1
    assert p0["wins"] == 3 and p0["losses"] == 0 and p0["net_wins"] == 3
    assert p0["win_rate"] == 100.0
    assert p0["score"] == 1075
    assert p0["tier"] == "unicorn"
    assert p0["current_streak"] == 3
    assert p0["max_win_streak"] == 3

    # ids[9]：0 胜 3 负 -> 1000 - 60 = 940，触发保底 min_score=950（牛马 < 970）
    p9 = by_id[ids[9]]
    assert p9["wins"] == 0 and p9["losses"] == 3 and p9["net_wins"] == -3
    assert p9["score"] == 950
    assert p9["tier"] == "niuma"
    assert p9["current_streak"] == -3

    # ids[4] 混打那局发包不算，仅 1 胜 0 负 -> 在定级区
    assert ids[4] in unranked_by_id
    assert unranked_by_id[ids[4]]["games"] == 1
    assert unranked_by_id[ids[4]]["wins"] == 1
    assert unranked_by_id[ids[4]]["tier"] == "unranked"
    assert unranked_by_id[ids[4]]["rank"] is None

    # ids[5] 混打那局发包不算，仅 0 胜 1 负 -> 在定级区
    assert ids[5] in unranked_by_id
    assert unranked_by_id[ids[5]]["games"] == 1
    assert unranked_by_id[ids[5]]["losses"] == 1

    # 恢复撤回场次 s_void：ids[0] 变为 3胜1负=1055（上等马），ids[9] 变为 1胜3负=970（下等马）
    # 注意保底分按时间顺序回放：980 -> 960 -> 950(触底) -> 赢一局 +25 => 975！
    assert (
        client.post(
            f"/api/v1/sessions/{s_void['id']}/restore",
            headers=admin_headers,
        ).status_code
        == 200
    )
    ov2 = client.get("/api/v1/honors/overview", headers=admin_headers).json()
    by_id2 = {item["player_id"]: item for item in ov2["items"]}
    assert by_id2[ids[0]]["score"] == 1055
    assert by_id2[ids[0]]["tier"] == "top"
    assert by_id2[ids[9]]["score"] == 975
    assert by_id2[ids[9]]["tier"] == "low"

    # 黑名单玩家自动从荣誉榜剔除
    assert (
        client.patch(
            f"/api/v1/players/{ids[9]}",
            json={"is_blacklisted": True},
            headers=admin_headers,
        ).status_code
        == 200
    )
    ov_bl = client.get("/api/v1/honors/overview", headers=admin_headers).json()
    assert ids[9] not in {i["player_id"] for i in ov_bl["items"]}

    # 周期筛选：设赛季起算日为 2026-12-04，仅保留 s_skip 与 s_void（共 2 局）
    assert (
        client.put(
            "/api/v1/honors/config",
            json={"season_start_date": "2026-12-04"},
            headers=admin_headers,
        ).status_code
        == 200
    )
    ov_season = client.get(
        "/api/v1/honors/overview", params={"period": "season"}, headers=admin_headers
    ).json()
    assert ov_season["total_sessions"] == 2
    assert "2026-12-04" in ov_season["period_label"]

    ov_all = client.get(
        "/api/v1/honors/overview", params={"period": "all"}, headers=admin_headers
    ).json()
    assert ov_all["total_sessions"] == 4

    # 排序维度：按 net_wins 与 win_rate
    ov_net = client.get(
        "/api/v1/honors/overview",
        params={"period": "all", "sort": "net_wins"},
        headers=admin_headers,
    ).json()
    assert ov_net["sort"] == "net_wins"
    assert ov_net["items"][0]["player_id"] == ids[0]

    # 按档位筛选
    ov_top = client.get(
        "/api/v1/honors/overview",
        params={"period": "all", "tier": "top"},
        headers=admin_headers,
    ).json()
    assert all(i["tier"] == "top" for i in ov_top["items"])
    assert ov_top["unranked_items"] == []

    # s_skip id used check
    assert s_skip["id"] > 0


def test_honors_portal_public_privacy_and_merchant_isolation(
    client, admin_headers, superadmin, monkeypatch
) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "public_roster_merchant_name", "默认商家")
    _enable_settle(client, admin_headers)
    # 开启玩家端与荣誉榜，但先关掉官网公开开关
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
            "/api/v1/honors/config",
            json={"enabled": True, "public_enabled": False, "score_name": "极光分", "min_games": 1},
            headers=admin_headers,
        ).status_code
        == 200
    )

    players = _create_10_players(client, admin_headers, prefix="公开测试")
    ids = [p["id"] for p in players]
    _settle(client, admin_headers, ids[0:5], ids[5:10], played_at="2026-12-05T18:00:00")

    # 官网公开关闭时返回 enabled=False 且空榜单
    pub_off = client.get("/api/v1/public/honors")
    assert pub_off.status_code == 200
    assert pub_off.json()["enabled"] is False
    assert pub_off.json()["items"] == []

    # 开启官网公开后，免登录可查完整 ID 榜单且绝不暴露 player_id / 余额 / 备注等敏感信息
    assert (
        client.put(
            "/api/v1/honors/config",
            json={"public_enabled": True},
            headers=admin_headers,
        ).status_code
        == 200
    )
    pub_on = client.get("/api/v1/public/honors")
    assert pub_on.status_code == 200
    data = pub_on.json()
    assert data["enabled"] is True
    assert data["public_enabled"] is True
    assert data["score_name"] == "极光分"
    assert len(data["items"]) == 10
    sample = data["items"][0]
    assert sample["game_id"].startswith("公开测试")
    for forbidden in ("player_id", "deposit_cents", "bonus_cents", "remark", "custom_tea_cents"):
        assert forbidden not in sample

    # 玩家端登录后查看荣誉榜与本人状态
    cred = client.post(
        f"/api/v1/players/{ids[0]}/portal-credential", headers=admin_headers
    ).json()
    login = client.post(
        "/api/v1/player-portal/login/token", json={"token": cred["portal_token"]}
    )
    assert login.status_code == 200
    p_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    my_honor = client.get("/api/v1/player-portal/me/honor", headers=p_headers)
    assert my_honor.status_code == 200
    mh = my_honor.json()
    assert mh["enabled"] is True
    assert mh["has_record"] is True
    assert mh["entry"]["score"] == 1025
    assert mh["entry"]["wins"] == 1
    assert "player_id" not in mh["entry"]

    portal_board = client.get("/api/v1/player-portal/honors", headers=p_headers)
    assert portal_board.status_code == 200
    assert len(portal_board.json()["items"]) == 10
    p_sample = portal_board.json()["items"][0]
    assert p_sample["player_id"] in ids
    for forbidden in ("deposit_cents", "bonus_cents", "remark", "custom_tea_cents"):
        assert forbidden not in p_sample

    # 多商家隔离：另一家门店看不到本门店数据
    other_m_id = create_merchant_direct("别家电竞馆")
    other_u = create_user_direct(
        "other_honor_admin", role="admin", display_name="别家店长", merchant_id=other_m_id
    )
    other_ov = client.get("/api/v1/honors/overview", headers=other_u["headers"]).json()
    assert other_ov["total_players"] == 0
    assert other_ov["config"]["score_name"] == "荣耀分"


def test_honors_community_titles_highlights_reactions_motto_and_profile(
    client, admin_headers, staff_headers, monkeypatch
) -> None:
    from app.config import settings
    from app.timeutil import now_cn

    monkeypatch.setattr(settings, "public_roster_merchant_name", "默认商家")
    _enable_settle(client, admin_headers)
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
            "/api/v1/honors/config",
            json={
                "enabled": True,
                "public_enabled": True,
                "score_name": "极光分",
                "base_score": 1000,
                "win_delta": 25,
                "loss_delta": 20,
                "min_games": 3,
                "unicorn_min": 1075,
                "top_min": 1030,
                "middle_min": 990,
                "low_min": 950,
            },
            headers=admin_headers,
        ).status_code
        == 200
    )

    players = _create_10_players(client, admin_headers, prefix="社区")
    ids = [p["id"] for p in players]
    today = now_cn().date().isoformat()

    # 连打 5 局：0..4 一直赢（5连胜触发连胜狂魔/独角马王/连胜快讯/晋升快讯），第 6 局由 5..9 终结 0..4 连胜
    for idx in range(5):
        _settle(
            client,
            admin_headers,
            ids[0:5],
            ids[5:10],
            played_at=f"{today}T1{idx}:00:00",
        )
    _settle(
        client,
        admin_headers,
        ids[5:10],
        ids[0:5],
        played_at=f"{today}T16:00:00",
    )

    # 登录 2 个玩家：ids[0] 与 ids[5]
    c0 = client.post(
        f"/api/v1/players/{ids[0]}/portal-credential", headers=admin_headers
    ).json()
    h0 = {
        "Authorization": f"Bearer {client.post('/api/v1/player-portal/login/token', json={'token': c0['portal_token']}).json()['access_token']}"
    }
    c5 = client.post(
        f"/api/v1/players/{ids[5]}/portal-credential", headers=admin_headers
    ).json()
    h5 = {
        "Authorization": f"Bearer {client.post('/api/v1/player-portal/login/token', json={'token': c5['portal_token']}).json()['access_token']}"
    }

    # 玩家 5 给玩家 0 发一条匿名评论并点赞，玩家 0 再设一条荣誉宣言
    cm = client.post(
        f"/api/v1/player-portal/wall/{ids[0]}/comments",
        json={"content": "这把打野太猛了", "is_anonymous": True},
        headers=h5,
    )
    assert cm.status_code == 201
    assert (
        client.post(
            f"/api/v1/player-portal/comments/{cm.json()['id']}/like",
            headers=h0,
        ).status_code
        == 200
    )

    # 宣言超 20 字报错，合法宣言会去除换行
    assert (
        client.put(
            "/api/v1/player-portal/me/honor-motto",
            json={"motto": "一" * 21},
            headers=h0,
        ).status_code
        == 400
    )
    motto_res = client.put(
        "/api/v1/player-portal/me/honor-motto",
        json={"motto": " 只玩  亚索\n求带 "},
        headers=h0,
    )
    assert motto_res.status_code == 200
    assert motto_res.json()["honor_motto"] == "只玩 亚索 求带"

    # 表态：不能给自己点；给别人点可累计，同日再点自动取消
    assert (
        client.post(
            f"/api/v1/player-portal/honors/{ids[0]}/react",
            json={"reaction_type": "worship"},
            headers=h0,
        ).status_code
        == 400
    )
    r1 = client.post(
        f"/api/v1/player-portal/honors/{ids[0]}/react",
        json={"reaction_type": "worship"},
        headers=h5,
    )
    assert r1.status_code == 200
    assert r1.json()["reacted"] is True
    assert r1.json()["reactions"]["worship"] == 1
    assert "worship" in r1.json()["my_reactions"]

    r2 = client.post(
        f"/api/v1/player-portal/honors/{ids[0]}/react",
        json={"reaction_type": "challenge"},
        headers=h5,
    )
    assert r2.status_code == 200
    assert r2.json()["reactions"]["challenge"] == 1

    # 取消 worship
    r3 = client.post(
        f"/api/v1/player-portal/honors/{ids[0]}/react",
        json={"reaction_type": "worship"},
        headers=h5,
    )
    assert r3.status_code == 200
    assert r3.json()["reacted"] is False
    assert r3.json()["reactions"]["worship"] == 0

    # 再点回 worship 供后续档案校验
    assert (
        client.post(
            f"/api/v1/player-portal/honors/{ids[0]}/react",
            json={"reaction_type": "worship"},
            headers=h5,
        ).status_code
        == 200
    )

    # 拉取玩家端荣誉榜，验证称号、快讯、宣言、评论数/热评、表态
    board = client.get("/api/v1/player-portal/honors", headers=h5).json()
    assert len(board["title_leaders"]) >= 3
    leader_keys = {x["key"] for x in board["title_leaders"]}
    assert {"king", "streak_king", "ironman", "dark_horse"}.issubset(leader_keys)
    assert any(h["kind"] == "streak_break" for h in board["highlights"])
    assert any(h["kind"] == "win_streak" for h in board["highlights"])

    row0 = next(i for i in board["items"] if i["player_id"] == ids[0])
    assert row0["honor_motto"] == "只玩 亚索 求带"
    assert row0["comment_count"] == 1
    assert row0["top_comment"]["content"] == "这把打野太猛了"
    assert row0["top_comment"]["author_name"] == "匿名玩家"
    assert "real_author_game_id" not in row0["top_comment"]
    assert row0["reactions"]["worship"] == 1
    assert "worship" in row0["my_reactions"]
    assert "challenge" in row0["my_reactions"]

    # 玩家档案：验证黄金搭档、宿敌、实名表态名单与隐私隔离
    prof = client.get(
        f"/api/v1/player-portal/honors/{ids[0]}/profile", headers=h5
    )
    assert prof.status_code == 200
    pd = prof.json()
    assert pd["honor_motto"] == "只玩 亚索 求带"
    assert pd["relations"]["best_partner"]["games"] == 6
    assert pd["relations"]["best_partner"]["wins"] == 5
    assert pd["relations"]["prey"]["games"] == 6
    assert pd["relations"]["prey"]["wins"] == 5
    assert players[5]["game_id"] in pd["recent_reactors"]["worship"]
    for forbidden in ("deposit_cents", "bonus_cents", "remark", "custom_tea_cents"):
        assert forbidden not in pd

    # 公开接口不泄露 player_id / honor_motto / reactions
    pub = client.get("/api/v1/public/honors").json()
    for forbidden in ("player_id", "honor_motto", "reactions", "comment_count", "top_comment"):
        assert forbidden not in pub["items"][0]
    for hl in pub["highlights"]:
        assert "player_id" not in hl
    for tl in pub["title_leaders"]:
        assert "player_id" not in tl

    # 店员不能清空宣言，管理员可以清空并写审计日志
    assert (
        client.delete(
            f"/api/v1/player-wall/{ids[0]}/honor-motto", headers=staff_headers
        ).status_code
        == 403
    )
    cleared = client.delete(
        f"/api/v1/player-wall/{ids[0]}/honor-motto", headers=admin_headers
    )
    assert cleared.status_code == 200
    assert cleared.json()["old_motto"] == "只玩 亚索 求带"

    me0 = client.get("/api/v1/player-portal/me", headers=h0).json()
    assert me0["honor_motto"] == ""

    # 跨商家表态返回 404
    other_m_id = create_merchant_direct("别家荣誉馆")
    other_admin = create_user_direct(
        "other_m_honor_admin", role="admin", display_name="别家馆长", merchant_id=other_m_id
    )
    other_p = new_player(client, other_admin["headers"], "别家玩家")
    assert (
        client.post(
            f"/api/v1/player-portal/honors/{other_p['id']}/react",
            json={"reaction_type": "cheer"},
            headers=h0,
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/player-portal/honors/{other_p['id']}/profile",
            headers=h0,
        ).status_code
        == 404
    )

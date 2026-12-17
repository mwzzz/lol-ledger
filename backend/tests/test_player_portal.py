"""玩家端：门店开关、专属链接/查询码、个人账单隔离、全员 ID 评论墙（匿名/回复/点赞/频控/管理员审核）。"""

from __future__ import annotations

from app.services import player_portal as portal_service
from tests.conftest import create_merchant_direct, create_user_direct
from tests.test_players import new_player
from tests.test_sessions import create_session


def _enable_portal(client, admin_headers) -> None:
    res = client.patch(
        "/api/v1/settings",
        json={"player_portal_enabled": True},
        headers=admin_headers,
    )
    assert res.status_code == 200
    assert res.json()["player_portal_enabled"] is True


def test_portal_switch_credentials_reset_and_isolation(
    client, admin_headers, staff_headers
) -> None:
    portal_service.clear_login_rate_limits()

    # 默认关闭玩家端
    s0 = client.get("/api/v1/settings", headers=admin_headers).json()
    assert s0["player_portal_enabled"] is False

    # 店员不可改玩家端开关
    assert (
        client.patch(
            "/api/v1/settings",
            json={"player_portal_enabled": True},
            headers=staff_headers,
        ).status_code
        == 403
    )

    p1 = new_player(client, admin_headers, "亚索本索")
    p2 = new_player(client, admin_headers, "盲僧本僧")
    # 给 p1 设内部备注、专属茶水、充值与开局
    assert (
        client.patch(
            f"/api/v1/players/{p1['id']}",
            json={"remark": "店员内部秘密备注", "custom_tea_cents": 100},
            headers=admin_headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/players/{p1['id']}/deposits",
            json={"amount_cents": 5000, "note": "微信收款"},
            headers=staff_headers,
        ).status_code
        == 201
    )
    create_session(client, staff_headers, [p1["id"], p2["id"]], tea=300)

    # 店员可生成/获取查询码，但不可重置（403）
    cred_res = client.post(
        f"/api/v1/players/{p1['id']}/portal-credential", headers=staff_headers
    )
    assert cred_res.status_code == 200
    cred = cred_res.json()
    assert cred["portal_enabled"] is False
    assert len(cred["portal_code"]) == 6
    assert cred["portal_path"].startswith("/p?t=")
    assert (
        client.post(
            f"/api/v1/players/{p1['id']}/portal-credential",
            params={"reset": "true"},
            headers=staff_headers,
        ).status_code
        == 403
    )

    # 门店未开启玩家端时，token/code 登录均被 403 拒绝
    assert (
        client.post(
            "/api/v1/player-portal/login/token",
            json={"token": cred["portal_token"]},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/player-portal/login/code",
            json={"game_id": p1["game_id"], "code": cred["portal_code"]},
        ).status_code
        == 403
    )

    # 管理员开启玩家端
    _enable_portal(client, admin_headers)

    # 通过专属 token 登录
    tok_login = client.post(
        "/api/v1/player-portal/login/token",
        json={"token": cred["portal_token"]},
    )
    assert tok_login.status_code == 200
    p1_headers = {"Authorization": f"Bearer {tok_login.json()['access_token']}"}

    # 通过游戏 ID + 6位查询码登录（大小写不敏感）
    code_login = client.post(
        "/api/v1/player-portal/login/code",
        json={"game_id": p1["game_id"], "code": cred["portal_code"].lower()},
    )
    assert code_login.status_code == 200

    # 令牌互斥：玩家令牌不可访问店员端；店员令牌不可访问玩家端
    assert client.get("/api/v1/players", headers=p1_headers).status_code == 401
    assert client.get("/api/v1/player-portal/me", headers=admin_headers).status_code == 401

    # 我的账单：仅返回本人余额与流水，且不含 remark / is_blacklisted / custom_tea_cents
    me = client.get("/api/v1/player-portal/me", headers=p1_headers).json()
    assert me["id"] == p1["id"]
    assert me["deposit_cents"] == 4900  # 5000 - 专属茶水 100
    assert me["games_played"] == 1
    assert "remark" not in me
    assert "is_blacklisted" not in me
    assert "custom_tea_cents" not in me

    ledger = client.get("/api/v1/player-portal/me/ledger", headers=p1_headers).json()
    assert ledger["total"] == 2
    assert {item["reason"] for item in ledger["items"]} == {"add_deposit", "normal_deduct"}
    assert all(item["operator_name"] for item in ledger["items"])

    # 管理员重置查询码 -> 旧令牌和旧查询码立刻失效
    reset_res = client.post(
        f"/api/v1/players/{p1['id']}/portal-credential",
        params={"reset": "true"},
        headers=admin_headers,
    )
    assert reset_res.status_code == 200
    new_cred = reset_res.json()
    assert new_cred["portal_token"] != cred["portal_token"]

    assert client.get("/api/v1/player-portal/me", headers=p1_headers).status_code == 401
    assert (
        client.post(
            "/api/v1/player-portal/login/token",
            json={"token": cred["portal_token"]},
        ).status_code
        == 401
    )

    # 门店关闭玩家端 -> 新令牌也会立即失效
    new_login = client.post(
        "/api/v1/player-portal/login/token",
        json={"token": new_cred["portal_token"]},
    )
    assert new_login.status_code == 200
    new_headers = {"Authorization": f"Bearer {new_login.json()['access_token']}"}
    assert (
        client.patch(
            "/api/v1/settings",
            json={"player_portal_enabled": False},
            headers=admin_headers,
        ).status_code
        == 200
    )
    assert client.get("/api/v1/player-portal/me", headers=new_headers).status_code == 401


def test_player_wall_comments_replies_likes_anonymous_and_admin_moderation(
    client, admin_headers, staff_headers, superadmin
) -> None:
    portal_service.clear_login_rate_limits()
    _enable_portal(client, admin_headers)

    p1 = new_player(client, admin_headers, "上单战神")
    p2 = new_player(client, admin_headers, "打野节奏")
    p_black = new_player(client, admin_headers, "黑名单号")
    assert (
        client.patch(
            f"/api/v1/players/{p_black['id']}",
            json={"is_blacklisted": True},
            headers=admin_headers,
        ).status_code
        == 200
    )

    c1 = client.post(
        f"/api/v1/players/{p1['id']}/portal-credential", headers=admin_headers
    ).json()
    c2 = client.post(
        f"/api/v1/players/{p2['id']}/portal-credential", headers=admin_headers
    ).json()

    h1 = {
        "Authorization": "Bearer "
        + client.post(
            "/api/v1/player-portal/login/token", json={"token": c1["portal_token"]}
        ).json()["access_token"]
    }
    h2 = {
        "Authorization": "Bearer "
        + client.post(
            "/api/v1/player-portal/login/token", json={"token": c2["portal_token"]}
        ).json()["access_token"]
    }

    # 未登录不能访问玩家墙
    assert client.get("/api/v1/player-portal/wall").status_code == 401

    # 玩家墙排除黑名单
    wall0 = client.get("/api/v1/player-portal/wall", headers=h1).json()
    wall_ids = {item["id"] for item in wall0["items"]}
    assert p1["id"] in wall_ids
    assert p2["id"] in wall_ids
    assert p_black["id"] not in wall_ids

    # p1 匿名评论 p2（主评论）
    r_root = client.post(
        f"/api/v1/player-portal/wall/{p2['id']}/comments",
        json={"content": "这把节奏带得飞起", "is_anonymous": True},
        headers=h1,
    )
    assert r_root.status_code == 201
    root_id = r_root.json()["id"]
    assert r_root.json()["author_name"] == "匿名玩家"
    assert r_root.json()["real_author_game_id"] is None

    # p2 实名回复该主评论
    r_reply = client.post(
        f"/api/v1/player-portal/wall/{p2['id']}/comments",
        json={
            "content": "谢谢老铁！",
            "is_anonymous": False,
            "parent_id": root_id,
        },
        headers=h2,
    )
    assert r_reply.status_code == 201
    reply_id = r_reply.json()["id"]

    # 禁止回复子评论（单层楼中楼）
    assert (
        client.post(
            f"/api/v1/player-portal/wall/{p2['id']}/comments",
            json={"content": "再套一层", "parent_id": reply_id},
            headers=h1,
        ).status_code
        == 400
    )

    # 点赞与取消赞
    like1 = client.post(
        f"/api/v1/player-portal/comments/{root_id}/like", headers=h2
    ).json()
    assert like1["liked"] is True
    assert like1["like_count"] == 1
    like2 = client.post(
        f"/api/v1/player-portal/comments/{root_id}/like", headers=h2
    ).json()
    assert like2["liked"] is False
    assert like2["like_count"] == 0

    # 玩家墙排序：p2（2 条评论）排在 p1（0 条评论）前面
    wall1 = client.get("/api/v1/player-portal/wall", headers=h1).json()
    assert wall1["items"][0]["id"] == p2["id"]
    assert wall1["items"][0]["comment_count"] == 2
    assert wall1["max_comment_count"] == 2

    # 玩家端看匿名评论看不到真实作者；店员也看不到真实作者；只有管理员能看到真实作者
    p_view = client.get(
        f"/api/v1/player-portal/wall/{p2['id']}/comments", headers=h2
    ).json()
    assert p_view["items"][0]["real_author_game_id"] is None
    assert p_view["items"][0]["can_delete"] is False

    staff_view = client.get(
        f"/api/v1/player-wall/{p2['id']}/comments", headers=staff_headers
    ).json()
    assert staff_view["items"][0]["real_author_game_id"] is None
    assert staff_view["items"][0]["can_delete"] is False
    assert (
        client.delete(
            f"/api/v1/player-wall/comments/{root_id}", headers=staff_headers
        ).status_code
        == 403
    )

    admin_view = client.get(
        f"/api/v1/player-wall/{p2['id']}/comments", headers=admin_headers
    ).json()
    assert admin_view["items"][0]["real_author_game_id"] == "上单战神"
    assert admin_view["items"][0]["can_delete"] is True

    # p2 不能删除 p1 的评论（403），但可以删自己的回复
    assert (
        client.delete(
            f"/api/v1/player-portal/comments/{root_id}", headers=h2
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/api/v1/player-portal/comments/{reply_id}", headers=h2
        ).status_code
        == 200
    )

    # 频控：p1 一分钟内已发 1 条，再发 2 条成功，第 4 条触发 429
    assert (
        client.post(
            f"/api/v1/player-portal/wall/{p2['id']}/comments",
            json={"content": "第2条"},
            headers=h1,
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/player-portal/wall/{p2['id']}/comments",
            json={"content": "第3条"},
            headers=h1,
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/player-portal/wall/{p2['id']}/comments",
            json={"content": "第4条超频"},
            headers=h1,
        ).status_code
        == 429
    )

    # 管理员删除主评论
    del_res = client.delete(
        f"/api/v1/player-wall/comments/{root_id}", headers=admin_headers
    )
    assert del_res.status_code == 200
    assert del_res.json()["deleted_count"] == 1

    # 商家隔离 & 清空商家数据时连带清理玩家评论
    m2_id = create_merchant_direct("玩家墙二店")
    m2_admin = create_user_direct("pw_boss2", role="admin", display_name="二店长", merchant_id=m2_id)
    assert (
        client.get(
            f"/api/v1/player-wall/{p2['id']}/comments", headers=m2_admin["headers"]
        ).status_code
        == 404
    )
    purge = client.post(
        f"/api/v1/platform/merchants/{m2_id}/purge",
        json={"confirm_name": "玩家墙二店", "note": "清理"},
        headers=superadmin["headers"],
    )
    assert purge.status_code == 200


def test_player_wall_sort_by_comments_then_games_played(
    client, admin_headers, staff_headers
) -> None:
    portal_service.clear_login_rate_limits()
    _enable_portal(client, admin_headers)

    p_2c_0g = new_player(client, admin_headers, "A两评零局")
    p_1c_1g = new_player(client, admin_headers, "B一评一局")
    p_0c_3g = new_player(client, admin_headers, "Z零评三局")
    p_0c_1g = new_player(client, admin_headers, "M零评一局")
    p_0c_0g = new_player(client, admin_headers, "A零评零局")

    # 开 3 局，让 p_0c_3g=3局, p_1c_1g=1局, p_0c_1g=1局
    create_session(client, staff_headers, [p_0c_3g["id"], p_1c_1g["id"]], tea=200)
    create_session(client, staff_headers, [p_0c_3g["id"], p_0c_1g["id"]], tea=200)
    create_session(client, staff_headers, [p_0c_3g["id"]], tea=200)

    # 给 p_0c_0g 签玩家端登录用来发评论
    cred = client.post(
        f"/api/v1/players/{p_0c_0g['id']}/portal-credential", headers=admin_headers
    ).json()
    ptok = client.post(
        "/api/v1/player-portal/login/token", json={"token": cred["portal_token"]}
    ).json()["access_token"]
    ph = {"Authorization": f"Bearer {ptok}"}

    for _ in range(2):
        assert (
            client.post(
                f"/api/v1/player-portal/wall/{p_2c_0g['id']}/comments",
                json={"content": "热度高"},
                headers=ph,
            ).status_code
            == 201
        )
    assert (
        client.post(
            f"/api/v1/player-portal/wall/{p_1c_1g['id']}/comments",
            json={"content": "一条评论"},
            headers=ph,
        ).status_code
        == 201
    )

    expected = [
        p_2c_0g["id"],  # 2 评 0 局
        p_1c_1g["id"],  # 1 评 1 局
        p_0c_3g["id"],  # 0 评 3 局
        p_0c_1g["id"],  # 0 评 1 局
        p_0c_0g["id"],  # 0 评 0 局
    ]

    player_wall = client.get("/api/v1/player-portal/wall", headers=ph).json()
    assert [item["id"] for item in player_wall["items"]] == expected

    admin_wall = client.get("/api/v1/player-wall", headers=admin_headers).json()
    assert [item["id"] for item in admin_wall["items"]] == expected

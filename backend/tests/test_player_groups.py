"""按账号独立的玩家自定义快捷筛选分组接口与隔离测试。"""

from __future__ import annotations


def _new_player(client, headers, game_id: str) -> dict:
    resp = client.post("/api/v1/players", json={"game_id": game_id}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_player_groups_crud_isolation_and_filter(client, admin_headers, staff) -> None:
    p1 = _new_player(client, admin_headers, "常客甲")
    p2 = _new_player(client, admin_headers, "常客乙")
    p3 = _new_player(client, admin_headers, "路人丙")

    # 管理员创建两个分组
    g1 = client.post(
        "/api/v1/player-groups",
        json={"name": "我的常客", "player_ids": [p1["id"], p2["id"]]},
        headers=admin_headers,
    )
    assert g1.status_code == 201, g1.text
    g1_id = g1.json()["id"]
    assert g1.json()["count"] == 2

    # 同名判重
    dup = client.post(
        "/api/v1/player-groups",
        json={"name": "我的常客"},
        headers=admin_headers,
    )
    assert dup.status_code == 400

    # 空分组
    g_empty = client.post(
        "/api/v1/player-groups",
        json={"name": "空分组"},
        headers=admin_headers,
    )
    assert g_empty.status_code == 201, g_empty.text
    g_empty_id = g_empty.json()["id"]

    # 按分组筛选 + 与关键词叠加
    res_g1 = client.get(f"/api/v1/players?group_id={g1_id}", headers=admin_headers)
    assert res_g1.status_code == 200
    assert {item["id"] for item in res_g1.json()["items"]} == {p1["id"], p2["id"]}
    assert res_g1.json()["total"] == 2

    res_kw = client.get(
        f"/api/v1/players?group_id={g1_id}&keyword=甲", headers=admin_headers
    )
    assert [item["id"] for item in res_kw.json()["items"]] == [p1["id"]]

    # 空分组返回 0 条
    res_empty = client.get(
        f"/api/v1/players?group_id={g_empty_id}", headers=admin_headers
    )
    assert res_empty.status_code == 200
    assert res_empty.json()["total"] == 0
    assert res_empty.json()["items"] == []

    # 账号隔离：staff 看不到 admin 的分组，也不能操作或用来筛选
    staff_list = client.get("/api/v1/player-groups", headers=staff["headers"]).json()
    assert staff_list == []
    assert (
        client.get(f"/api/v1/players?group_id={g1_id}", headers=staff["headers"]).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/player-groups/{g1_id}",
            json={"name": "偷改"},
            headers=staff["headers"],
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/v1/player-groups/{g1_id}", headers=staff["headers"]
        ).status_code
        == 404
    )

    # staff 可以创建同名分组（按账号独立，互不冲突）
    sg = client.post(
        "/api/v1/player-groups",
        json={"name": "我的常客", "player_ids": [p3["id"]]},
        headers=staff["headers"],
    )
    assert sg.status_code == 201, sg.text
    assert sg.json()["count"] == 1

    # 单玩家加入/移出分组
    add_r = client.post(
        f"/api/v1/player-groups/{g1_id}/members/{p3['id']}", headers=admin_headers
    )
    assert add_r.status_code == 200
    assert add_r.json()["count"] == 3

    rm_r = client.delete(
        f"/api/v1/player-groups/{g1_id}/members/{p1['id']}", headers=admin_headers
    )
    assert rm_r.status_code == 200
    assert set(rm_r.json()["player_ids"]) == {p2["id"], p3["id"]}

    # 改名与删除
    upd_r = client.patch(
        f"/api/v1/player-groups/{g1_id}",
        json={"name": "VIP常客"},
        headers=admin_headers,
    )
    assert upd_r.status_code == 200
    assert upd_r.json()["name"] == "VIP常客"

    del_r = client.delete(f"/api/v1/player-groups/{g1_id}", headers=admin_headers)
    assert del_r.status_code == 204
    assert len(client.get("/api/v1/player-groups", headers=admin_headers).json()) == 1

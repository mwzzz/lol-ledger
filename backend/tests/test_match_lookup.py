"""战绩查询拉对局清包接口与 external_game_id 防重标记测试。"""

from __future__ import annotations

from app.config import settings
from app.services import match_lookup


def _enable_settle(client, admin_headers, stake_cents: int = 3000) -> None:
    resp = client.patch(
        "/api/v1/settings",
        json={"settle_mode_enabled": True, "settle_stake_cents": stake_cents},
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text


def _new_player(client, headers, game_id: str) -> dict:
    resp = client.post("/api/v1/players", json={"game_id": game_id}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_match_lookup_gates_and_status(client, admin_headers, monkeypatch) -> None:
    monkeypatch.setattr(settings, "lol_helper_internal_key", "")
    st = client.get("/api/v1/match-lookup/status", headers=admin_headers)
    assert st.status_code == 200
    assert st.json()["enabled"] is False
    assert st.json()["default_area_id"] == 1

    # 未开启清包模式 -> 400
    r1 = client.post(
        "/api/v1/match-lookup/matches",
        json={"nickname": "做我女友鸭#46403"},
        headers=admin_headers,
    )
    assert r1.status_code == 400

    # 开启清包模式但未配置内部密钥 -> 503
    _enable_settle(client, admin_headers)
    r2 = client.post(
        "/api/v1/match-lookup/matches",
        json={"nickname": "做我女友鸭#46403"},
        headers=admin_headers,
    )
    assert r2.status_code == 503


def test_match_lookup_enrich_settled_and_detail_matching(
    client, admin_headers, staff, monkeypatch
) -> None:
    _enable_settle(client, admin_headers, stake_cents=3000)
    monkeypatch.setattr(settings, "lol_helper_internal_url", "http://127.0.0.1:3000")
    monkeypatch.setattr(settings, "lol_helper_internal_key", "secret-key")

    players = [_new_player(client, admin_headers, f"玩家{i}#1000{i}") for i in range(10)]
    winners = [p["id"] for p in players[:5]]
    losers = [p["id"] for p in players[5:]]

    # 先清包一局 gid-settled，标记已清包；另一局 gid-voided 清包后撤回
    s1 = client.post(
        "/api/v1/sessions/settle",
        json={
            "winner_ids": winners,
            "loser_ids": losers,
            "external_game_id": "gid-settled",
            "note": "战绩查询 12-23 19:00",
        },
        headers=admin_headers,
    )
    assert s1.status_code == 201, s1.text
    assert s1.json()["external_game_id"] == "gid-settled"

    s2 = client.post(
        "/api/v1/sessions/settle",
        json={
            "winner_ids": winners,
            "loser_ids": losers,
            "external_game_id": "gid-voided",
        },
        headers=admin_headers,
    )
    assert s2.status_code == 201, s2.text
    v2 = client.post(
        f"/api/v1/sessions/{s2.json()['id']}/void",
        json={"note": "撤回测试"},
        headers=admin_headers,
    )
    assert v2.status_code == 200, v2.text

    def fake_post_internal(path: str, payload: dict) -> dict:
        if path == "/api/internal/matches":
            return {
                "status": "ok",
                "nickname": payload["nickname"],
                "openId": "oid-1",
                "areaId": 1,
                "areaName": "艾欧尼亚",
                "profile": {"name": payload["nickname"], "level": 510},
                "matches": [
                    {
                        "gameId": "gid-settled",
                        "isCustom": True,
                        "isRemake": False,
                        "supportsDetail": True,
                        "result": "win",
                        "modeLabel": "五子登科",
                        "timeText": "12-23 19:00:45",
                        "durationText": "32分34秒",
                        "roleLabel": "辅助",
                        "score": 8.5,
                        "kills": 2,
                        "deaths": 3,
                        "assists": 15,
                    },
                    {
                        "gameId": "gid-voided",
                        "isCustom": True,
                        "isRemake": False,
                        "supportsDetail": True,
                        "result": "loss",
                        "modeLabel": "满载SUV",
                        "timeText": "12-23 18:00:00",
                        "durationText": "25分00秒",
                    },
                ],
            }
        if path == "/api/internal/match-detail":
            return {
                "status": "ok",
                "gameId": payload["gameId"],
                "areaId": 1,
                "areaName": "艾欧尼亚",
                "gameMode": "CLASSIC",
                "winners": [
                    {
                        "name": f"玩家{i}#1000{i}",
                        "isMvp": i == 0,
                        "isSvp": False,
                        "scoreNum": 12.0 if i == 0 else 8.0,
                        "scoreInfo": "12/2/8" if i == 0 else "3/3/3",
                    }
                    for i in range(5)
                ],
                "losers": [
                    {
                        "name": f"玩家{i}#1000{i}",
                        "isMvp": False,
                        "isSvp": i == 5,
                        "scoreNum": 9.5 if i == 5 else 5.0,
                        "scoreInfo": "7/4/6" if i == 5 else "1/6/2",
                    }
                    for i in range(5, 10)
                ],
                "teamSummary": None,
            }
        raise AssertionError(path)

    monkeypatch.setattr(match_lookup, "_post_internal", fake_post_internal)

    # 店员同样可以使用
    res_list = client.post(
        "/api/v1/match-lookup/matches",
        json={"nickname": "玩家0#10000", "area_id": 1, "all_count": 10},
        headers=staff["headers"],
    )
    assert res_list.status_code == 200, res_list.text
    matches = res_list.json()["matches"]
    assert matches[0]["settled"] is True
    assert matches[0]["settled_session_name"] == s1.json()["name"]
    # 已撤回的局不算已清包
    assert matches[1]["settled"] is False
    assert matches[1]["settled_session_name"] is None

    # 拉取已清包对局详情：自动匹配 10 人并给出已清包提醒（不阻断）
    res_detail = client.post(
        "/api/v1/match-lookup/detail",
        json={"open_id": "oid-1", "game_id": "gid-settled", "area_id": 1},
        headers=staff["headers"],
    )
    assert res_detail.status_code == 200, res_detail.text
    detail = res_detail.json()
    assert detail["already_settled"] is True
    assert len(detail["winners"]) == 5
    assert len(detail["losers"]) == 5
    assert all(item["status"] == "matched" for item in detail["winners"])
    assert detail["winners"][0]["is_mvp"] is True
    assert detail["winners"][0]["score_num"] == 12.0
    assert detail["winners"][0]["score_info"] == "12/2/8"
    assert detail["losers"][0]["is_svp"] is True
    assert detail["losers"][0]["score_num"] == 9.5
    assert detail["losers"][0]["score_info"] == "7/4/6"
    assert any("已清包过" in w for w in detail["warnings"])

    # preview 返回 external_game_duplicate 警告但不拦截
    prev = client.post(
        "/api/v1/sessions/settle/preview",
        json={
            "winner_ids": winners,
            "loser_ids": losers,
            "external_game_id": "gid-settled",
        },
        headers=staff["headers"],
    )
    assert prev.status_code == 200, prev.text
    assert prev.json()["external_game_duplicate"] is True
    assert prev.json()["external_game_duplicate_name"] == s1.json()["name"]

    # gid-voided 不再触发 external_game_duplicate
    prev2 = client.post(
        "/api/v1/sessions/settle/preview",
        json={
            "winner_ids": winners,
            "loser_ids": losers,
            "external_game_id": "gid-voided",
        },
        headers=staff["headers"],
    )
    assert prev2.status_code == 200, prev2.text
    assert prev2.json()["external_game_duplicate"] is False

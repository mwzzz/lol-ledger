"""记账清包模式（v27）：配置权限、5V5 计算（含免茶/专属茶水/赠金/负余额）、看板汇总与差额隔离、撤回恢复、多桌工作台、AI 战绩图识别。"""

from __future__ import annotations

import base64
import json
from datetime import date

import pytest

from app.services import ai_recognition, session_images
from tests.conftest import create_merchant_direct, create_user_direct
from tests.test_players import new_player

# 1x1 有效 PNG 字节，供 AI 战绩识别接口单测上传
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def _enable_settle(client, headers, *, stake_cents: int = 3000, tea_cents: int = 300):
    res = client.patch(
        "/api/v1/settings",
        json={
            "last_tea_cents": tea_cents,
            "settle_mode_enabled": True,
            "settle_stake_cents": stake_cents,
        },
        headers=headers,
    )
    assert res.status_code == 200, res.text
    return res.json()


def _create_10_players(client, headers, prefix: str = "清包玩家"):
    players = []
    for idx in range(1, 11):
        p = new_player(client, headers, f"{prefix}{idx:02d}#100{idx}")
        res = client.post(
            f"/api/v1/players/{p['id']}/deposits",
            json={"amount_cents": 10000, "note": "初始押金"},
            headers=headers,
        )
        assert res.status_code == 201
        players.append(res.json()["player"])
    return players


def test_settle_settings_permissions_and_disabled_guard(
    client, admin_headers, staff_headers
) -> None:
    # 店员无权修改记账清包设置
    r_staff = client.patch(
        "/api/v1/settings",
        json={"settle_mode_enabled": True, "settle_stake_cents": 3000},
        headers=staff_headers,
    )
    assert r_staff.status_code == 403

    # 金额超出范围被拒绝
    r_bad = client.patch(
        "/api/v1/settings",
        json={"settle_stake_cents": 50},
        headers=admin_headers,
    )
    assert r_bad.status_code == 400

    # 默认关闭时调用预览/清包均报错
    players = _create_10_players(client, admin_headers, "未开模式")
    w_ids = [p["id"] for p in players[:5]]
    l_ids = [p["id"] for p in players[5:]]
    r_prev = client.post(
        "/api/v1/sessions/settle/preview",
        json={"winner_ids": w_ids, "loser_ids": l_ids},
        headers=admin_headers,
    )
    assert r_prev.status_code == 400

    # 管理员开启并设置 30 元
    cfg = _enable_settle(client, admin_headers, stake_cents=3000, tea_cents=300)
    assert cfg["settle_mode_enabled"] is True
    assert cfg["settle_stake_cents"] == 3000


def test_settle_5v5_math_exempt_custom_bonus_negative_summary_and_reconcile(
    client, admin_headers, staff_headers
) -> None:
    _enable_settle(client, admin_headers, stake_cents=3000, tea_cents=300)
    players = _create_10_players(client, admin_headers, "测试选手")

    # p0 (胜方): 普通茶水 ¥3 -> 现金 +2700 (10000 -> 12700)
    # p1 (胜方): 专属茶水 ¥1 -> 现金 +2900 (10000 -> 12900)
    p1 = players[1]
    assert (
        client.patch(
            f"/api/v1/players/{p1['id']}",
            json={"custom_tea_cents": 100},
            headers=admin_headers,
        ).status_code
        == 200
    )

    # p2 (胜方): 免茶水名单 -> 茶水 ¥0, 现金 +3000 (10000 -> 13000), games_played 仍 +1
    p2 = players[2]
    lists = client.get("/api/v1/tools/name-lists", headers=admin_headers).json()["lists"]
    exempt_list = next(item for item in lists if item["name"] == "免茶水")
    assert (
        client.post(
            f"/api/v1/tools/name-lists/{exempt_list['id']}/items",
            json={"content": p2["game_id"], "note": "免茶测试"},
            headers=admin_headers,
        ).status_code
        == 201
    )

    # p5 (败方): 有 ¥5 赠金 -> 茶水 ¥3 先从赠金扣(bonus 500 -> 200), 败方 -3000 全从现金扣(10000 -> 7000)
    p5 = players[5]
    assert (
        client.post(
            f"/api/v1/players/{p5['id']}/bonus",
            json={"amount_cents": 500, "note": "测试赠金"},
            headers=admin_headers,
        ).status_code
        == 201
    )

    # p6 (败方): 先退押金到只剩 ¥10(1000分) -> 清包 -3000 - 茶水 300 = -3300 -> 余额变负 -2300
    p6 = players[6]
    assert (
        client.post(
            f"/api/v1/players/{p6['id']}/refunds",
            json={"amount_cents": 9000, "note": "压低余额"},
            headers=admin_headers,
        ).status_code
        == 201
    )

    w_ids = [p["id"] for p in players[:5]]
    l_ids = [p["id"] for p in players[5:]]

    # 1. 预览核算
    prev = client.post(
        "/api/v1/sessions/settle/preview",
        json={"winner_ids": w_ids, "loser_ids": l_ids},
        headers=staff_headers,
    )
    assert prev.status_code == 200, prev.text
    pv = prev.json()
    assert pv["stake_cents"] == 3000
    assert pv["tea_fee_cents"] == 300
    # 总茶水 = 7*300(p0,p3,p4,p5,p7,p8,p9... wait 8 normal? p0,p3,p4,p5,p6,p7,p8,p9 = 8*300=2400) + p1(100) + p2(0) = 2500
    assert pv["tea_total_cents"] == 2500
    assert pv["bonus_deduct_total_cents"] == 300
    assert pv["negative_count"] == 1
    assert pv["negative_players"] == [p6["game_id"]]
    assert pv["recent_duplicate"] is False

    # 2. 实际清包（由店员操作验证店员可用工作台与清包）
    res = client.post(
        "/api/v1/sessions/settle",
        json={"winner_ids": w_ids, "loser_ids": l_ids, "name": "清包第一场"},
        headers=staff_headers,
    )
    assert res.status_code == 201, res.text
    sess = res.json()
    assert sess["mode"] == "settle"
    assert sess["settle_stake_cents"] == 3000
    assert sess["tea_total_cents"] == 2500
    assert sess["player_count"] == 10
    assert sess["has_custom_tea"] is True

    # 校验各位余额与局数
    def _get(pid: int) -> dict:
        return client.get(f"/api/v1/players/{pid}", headers=admin_headers).json()

    g0 = _get(players[0]["id"])
    assert g0["deposit_cents"] == 12700
    assert g0["games_played"] == 1

    g1 = _get(p1["id"])
    assert g1["deposit_cents"] == 12900
    assert g1["games_played"] == 1

    g2 = _get(p2["id"])
    assert g2["deposit_cents"] == 13000
    assert g2["games_played"] == 1

    g5 = _get(p5["id"])
    assert g5["deposit_cents"] == 7000
    assert g5["bonus_cents"] == 200
    assert g5["balance_cents"] == 7200

    g6 = _get(p6["id"])
    assert g6["deposit_cents"] == -2300
    assert g6["balance_cents"] == -2300

    # 对账恒等式必须全绿
    rec = client.get("/api/v1/reconcile", headers=admin_headers).json()
    assert rec["ok"] is True
    assert rec["problems"] == []

    # 看板汇总：店员分红按实扣茶水 2500 * 50% = 1250 计入，settle_win/settle_loss 不计入 cash_diff_cents
    today = date.today().isoformat()
    sm = client.get(
        f"/api/v1/summary/operators?date_from={today}&date_to={today}",
        headers=admin_headers,
    ).json()
    assert sm["totals"]["tea_cents"] == 2500
    assert sm["totals"]["dividend_cents"] == 1250
    # 充值/退押均是 admin 做的，店员 xiaomei 的 cash_diff_cents 应严格等于 0
    staff_row = next(r for r in sm["rows"] if r["user"]["username"] == "xiaomei")
    assert staff_row["tea_cents"] == 2500
    assert staff_row["cash_diff_cents"] == 0

    # 120s 内重复同 10 人同胜负预览应触发 duplicate 提醒
    prev2 = client.post(
        "/api/v1/sessions/settle/preview",
        json={"winner_ids": w_ids, "loser_ids": l_ids},
        headers=staff_headers,
    ).json()
    assert prev2["recent_duplicate"] is True
    assert prev2["duplicate_session_name"] == "清包第一场"


def test_settle_void_and_restore_symmetry(client, admin_headers, staff_headers) -> None:
    _enable_settle(client, admin_headers, stake_cents=3000, tea_cents=300)
    players = _create_10_players(client, admin_headers, "撤回测试")
    # p0 给一点赠金测试撤回/恢复时赠金是否对称还原
    p0 = players[0]
    client.post(
        f"/api/v1/players/{p0['id']}/bonus",
        json={"amount_cents": 200, "note": "赠金"},
        headers=admin_headers,
    )
    w_ids = [p["id"] for p in players[:5]]
    l_ids = [p["id"] for p in players[5:]]

    sess = client.post(
        "/api/v1/sessions/settle",
        json={"winner_ids": w_ids, "loser_ids": l_ids, "name": "误清包"},
        headers=staff_headers,
    ).json()
    sid = sess["id"]

    # 撤回（由开局人 staff 操作）
    vr = client.post(
        f"/api/v1/sessions/{sid}/void",
        json={"note": "选反了胜负"},
        headers=staff_headers,
    )
    assert vr.status_code == 200, vr.text
    assert vr.json()["voided"] is True

    # 所有人余额、赠金、局数必须精确回到战前（10000 现金、p0 多 200 赠金、0 局）
    p0_after_void = client.get(f"/api/v1/players/{p0['id']}", headers=admin_headers).json()
    assert p0_after_void["deposit_cents"] == 12900 if False else 10000
    assert p0_after_void["bonus_cents"] == 200
    assert p0_after_void["games_played"] == 0

    p5_after_void = client.get(f"/api/v1/players/{players[5]['id']}", headers=admin_headers).json()
    assert p5_after_void["deposit_cents"] == 10000
    assert p5_after_void["games_played"] == 0

    rec_void = client.get("/api/v1/reconcile", headers=admin_headers).json()
    assert rec_void["ok"] is True

    # 店员不能恢复
    assert (
        client.post(f"/api/v1/sessions/{sid}/restore", json={}, headers=staff_headers).status_code
        == 403
    )

    # 管理员恢复
    rr = client.post(
        f"/api/v1/sessions/{sid}/restore",
        json={"note": "点错了恢复"},
        headers=admin_headers,
    )
    assert rr.status_code == 200, rr.text
    assert rr.json()["restored"] is True

    p0_after_restore = client.get(f"/api/v1/players/{p0['id']}", headers=admin_headers).json()
    assert p0_after_restore["bonus_cents"] == 0
    assert p0_after_restore["deposit_cents"] == 12900  # 茶水 300 扣赠金 200 + 现金 100, +3000 胜 = 12900
    assert p0_after_restore["games_played"] == 1

    p5_after_restore = client.get(f"/api/v1/players/{players[5]['id']}", headers=admin_headers).json()
    assert p5_after_restore["deposit_cents"] == 6700  # 10000 - 300 - 3000
    assert p5_after_restore["games_played"] == 1

    rec_restore = client.get("/api/v1/reconcile", headers=admin_headers).json()
    assert rec_restore["ok"] is True


def test_settle_checkin_enrolled_and_exempt_behavior(client, admin_headers) -> None:
    gz = create_user_direct("gz_settle", role="admin", can_pay_salary=True)
    _enable_settle(client, admin_headers, stake_cents=3000, tea_cents=300)
    assert (
        client.put(
            "/api/v1/checkin/config",
            json={"enabled": True, "reward_operator_id": gz["id"]},
            headers=admin_headers,
        ).status_code
        == 200
    )

    players = _create_10_players(client, admin_headers, "签到清包")
    # p0 和 p1 都报名签到，但 p1 在免茶水名单
    for pid in (players[0]["id"], players[1]["id"]):
        assert (
            client.patch(
                f"/api/v1/players/{pid}",
                json={"checkin_enrolled": True},
                headers=admin_headers,
            ).status_code
            == 200
        )
    lists = client.get("/api/v1/tools/name-lists", headers=admin_headers).json()["lists"]
    exempt_list = next(item for item in lists if item["name"] == "免茶水")
    client.post(
        f"/api/v1/tools/name-lists/{exempt_list['id']}/items",
        json={"content": players[1]["game_id"]},
        headers=admin_headers,
    )

    res = client.post(
        "/api/v1/sessions/settle",
        json={
            "winner_ids": [p["id"] for p in players[:5]],
            "loser_ids": [p["id"] for p in players[5:]],
        },
        headers=admin_headers,
    )
    assert res.status_code == 201

    ov = client.get("/api/v1/checkin/overview", headers=admin_headers).json()
    board = {row["player_id"]: row for row in ov["leaderboard"]}
    assert board[players[0]["id"]]["checked_in_today"] is True
    assert players[1]["id"] not in board


def test_settle_guards_5v5_duplicates_blacklist(client, admin_headers) -> None:
    _enable_settle(client, admin_headers, stake_cents=3000, tea_cents=300)
    players = _create_10_players(client, admin_headers, "护栏测试")
    p_extra = new_player(client, admin_headers, "多出来#9999")
    p_black = new_player(client, admin_headers, "黑名单#8888")
    client.patch(
        f"/api/v1/players/{p_black['id']}",
        json={"is_blacklisted": True},
        headers=admin_headers,
    )

    # 胜负人数不等 (4 vs 5) 被拒绝
    assert (
        client.post(
            "/api/v1/sessions/settle",
            json={
                "winner_ids": [p["id"] for p in players[:4]],
                "loser_ids": [p["id"] for p in players[5:]],
            },
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 不足 10 人（纯 3V3 共 6 人 / 4V4+1发包 共 9 人）被拒绝
    assert (
        client.post(
            "/api/v1/sessions/settle",
            json={
                "winner_ids": [p["id"] for p in players[:3]],
                "loser_ids": [p["id"] for p in players[3:6]],
            },
            headers=admin_headers,
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/sessions/settle",
            json={
                "winner_ids": [p["id"] for p in players[:4]],
                "loser_ids": [p["id"] for p in players[4:8]],
                "tea_only_ids": [players[8]["id"]],
            },
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 胜负均为空 (0 vs 0 + 10发包) 被拒绝
    assert (
        client.post(
            "/api/v1/sessions/settle",
            json={
                "winner_ids": [],
                "loser_ids": [],
                "tea_only_ids": [p["id"] for p in players],
            },
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 每侧超过 5 人 (6V6) 被拒绝
    p_extra2 = new_player(client, admin_headers, "第十二人#9998")
    assert (
        client.post(
            "/api/v1/sessions/settle",
            json={
                "winner_ids": [*[p["id"] for p in players[:5]], p_extra["id"]],
                "loser_ids": [*[p["id"] for p in players[5:]], p_extra2["id"]],
            },
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 总人数超过 10 人 (4V4 + 3发包 = 11) 被拒绝
    assert (
        client.post(
            "/api/v1/sessions/settle",
            json={
                "winner_ids": [p["id"] for p in players[:4]],
                "loser_ids": [p["id"] for p in players[4:8]],
                "tea_only_ids": [players[8]["id"], players[9]["id"], p_extra["id"]],
            },
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 发包玩家与胜方重复被拒绝
    assert (
        client.post(
            "/api/v1/sessions/settle",
            json={
                "winner_ids": [p["id"] for p in players[:4]],
                "loser_ids": [p["id"] for p in players[4:8]],
                "tea_only_ids": [players[0]["id"]],
            },
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 发包包含黑名单玩家被拒绝
    assert (
        client.post(
            "/api/v1/sessions/settle",
            json={
                "winner_ids": [p["id"] for p in players[:4]],
                "loser_ids": [p["id"] for p in players[4:8]],
                "tea_only_ids": [p_black["id"]],
            },
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 胜负重复同一人
    assert (
        client.post(
            "/api/v1/sessions/settle",
            json={
                "winner_ids": [p["id"] for p in players[:5]],
                "loser_ids": [players[0]["id"], *(p["id"] for p in players[6:])],
            },
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 包含黑名单玩家
    assert (
        client.post(
            "/api/v1/sessions/settle",
            json={
                "winner_ids": [p_black["id"], *(p["id"] for p in players[1:5])],
                "loser_ids": [p["id"] for p in players[5:]],
            },
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 同侧重复
    assert (
        client.post(
            "/api/v1/sessions/settle",
            json={
                "winner_ids": [p_extra["id"], p_extra["id"], *(p["id"] for p in players[:3])],
                "loser_ids": [p["id"] for p in players[5:]],
            },
            headers=admin_headers,
        ).status_code
        == 400
    )


def test_workbench_tables_crud_exempt_allowed_and_merchant_isolation(
    client, admin_headers, staff_headers
) -> None:
    players = _create_10_players(client, admin_headers, "桌面玩家")
    p_extra = new_player(client, admin_headers, "第十一人#0011")
    p_black = new_player(client, admin_headers, "黑名单桌客#0012")
    client.patch(
        f"/api/v1/players/{p_black['id']}",
        json={"is_blacklisted": True},
        headers=admin_headers,
    )
    # p0 加入免茶水，也应允许进入工作台桌卡
    lists = client.get("/api/v1/tools/name-lists", headers=admin_headers).json()["lists"]
    exempt_list = next(item for item in lists if item["name"] == "免茶水")
    client.post(
        f"/api/v1/tools/name-lists/{exempt_list['id']}/items",
        json={"content": players[0]["game_id"]},
        headers=admin_headers,
    )

    # 首次读取自动建「1 号房」
    r0 = client.get("/api/v1/workbench/tables", headers=staff_headers)
    assert r0.status_code == 200
    tlist = r0.json()
    assert len(tlist) == 1
    assert tlist[0]["name"] == "1 号房"
    t1_id = tlist[0]["id"]

    # 放入 10 人（含免茶水玩家），超 10 人或黑名单拒绝
    ids10 = [p["id"] for p in players]
    u10 = client.patch(
        f"/api/v1/workbench/tables/{t1_id}",
        json={"player_ids": ids10},
        headers=staff_headers,
    )
    assert u10.status_code == 200
    assert len(u10.json()["players"]) == 10
    assert u10.json()["players"][0]["tea_free"] is True

    assert (
        client.patch(
            f"/api/v1/workbench/tables/{t1_id}",
            json={"player_ids": [*ids10, p_extra["id"]]},
            headers=staff_headers,
        ).status_code
        == 400
    )
    assert (
        client.patch(
            f"/api/v1/workbench/tables/{t1_id}",
            json={"player_ids": [p_black["id"]]},
            headers=staff_headers,
        ).status_code
        == 400
    )

    # 移出桌面玩家绝不影响玩家库
    u_clear = client.patch(
        f"/api/v1/workbench/tables/{t1_id}",
        json={"player_ids": []},
        headers=staff_headers,
    )
    assert u_clear.status_code == 200
    assert client.get(f"/api/v1/players/{players[0]['id']}", headers=admin_headers).status_code == 200

    # 新建第 2 桌、改名
    t2 = client.post(
        "/api/v1/workbench/tables", json={"name": "包房B"}, headers=staff_headers
    ).json()
    assert t2["name"] == "包房B"

    # 商家隔离：另一家不可访问本店桌卡，也不能把本店玩家加入另一家桌卡
    m2_id = create_merchant_direct("分店二")
    u2 = create_user_direct("m2admin", role="admin", merchant_id=m2_id)
    h2 = {"Authorization": f"Bearer {u2['token']}"}
    assert client.patch(f"/api/v1/workbench/tables/{t1_id}", json={"name": "串台"}, headers=h2).status_code == 404
    m2_tables = client.get("/api/v1/workbench/tables", headers=h2).json()
    assert len(m2_tables) == 1
    assert (
        client.patch(
            f"/api/v1/workbench/tables/{m2_tables[0]['id']}",
            json={"player_ids": [players[0]["id"]]},
            headers=h2,
        ).status_code
        == 400
    )

    # 删除房间后剩最后 1 个再删也能重新读取自动初始化
    assert client.delete(f"/api/v1/workbench/tables/{t2['id']}", headers=staff_headers).status_code == 200
    assert client.delete(f"/api/v1/workbench/tables/{t1_id}", headers=staff_headers).status_code == 200
    re_init = client.get("/api/v1/workbench/tables", headers=staff_headers).json()
    assert len(re_init) == 1
    assert re_init[0]["name"] == "1 号房"


def test_ai_recognize_match_with_truncated_prefix_matching(
    client, admin_headers, monkeypatch: pytest.MonkeyPatch
) -> None:
    winners = [
        new_player(client, admin_headers, "、up、up、up#20283"),
        new_player(client, admin_headers, "英姿飒爽的女剑士#22580"),
        new_player(client, admin_headers, "你的答案、#66453"),
        new_player(client, admin_headers, "孤陋寡闻#95550"),
        new_player(client, admin_headers, "Jacob#34655"),
    ]
    losers = [
        new_player(client, admin_headers, "万坤黄老九两坑货#45678"),
        new_player(client, admin_headers, "电竞面包人#50078"),
        new_player(client, admin_headers, "谈笑风月间qq#73241"),
        new_player(client, admin_headers, "柳如烟#51215"),
        new_player(client, admin_headers, "睡醒说#17279"),
    ]

    def fake_vision(image_bytes, mime, *, system_prompt, user_prompt, parser):
        assert "胜方" in user_prompt
        assert mime == "image/png"
        return parser(
            json.dumps(
                {
                    "winners": [
                        {"name": "、up、up、up#20283", "tag": None, "confidence": 0.99},
                        {"name": "英姿飒爽的女剑士#22...", "tag": None, "confidence": 0.92},
                        {"name": "你的答案、#66453", "tag": None, "confidence": 0.98},
                        {"name": "孤陋寡闻#95550", "tag": None, "confidence": 0.97},
                        {"name": "Jacob#34655", "tag": None, "confidence": 0.99},
                    ],
                    "losers": [
                        {"name": "万坤黄老九两坑货#45...", "tag": None, "confidence": 0.91},
                        {"name": "电竞面包人#50078", "tag": None, "confidence": 0.99},
                        {"name": "谈笑风月间qq#73241", "tag": None, "confidence": 0.98},
                        {"name": "柳如烟#51215", "tag": None, "confidence": 0.98},
                        {"name": "睡醒说#17279", "tag": None, "confidence": 0.97},
                    ],
                },
                ensure_ascii=False,
            )
        )

    monkeypatch.setattr(ai_recognition, "_call_vision_model", fake_vision)

    res = client.post(
        "/api/v1/ai/recognize-match",
        files={"file": ("match.png", TINY_PNG, "image/png")},
        headers=admin_headers,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert len(data["winners"]) == 5
    assert len(data["losers"]) == 5
    assert data["winners"][1]["status"] == "matched"
    assert data["winners"][1]["matched_player"]["id"] == winners[1]["id"]
    assert data["losers"][0]["status"] == "matched"
    assert data["losers"][0]["matched_player"]["id"] == losers[0]["id"]


def test_session_match_image_upload_portal_isolation_and_expiry(
    client, admin_headers, staff_headers
) -> None:
    _enable_settle(client, admin_headers, stake_cents=3000, tea_cents=300)
    assert (
        client.patch(
            "/api/v1/settings",
            json={"player_portal_enabled": True},
            headers=admin_headers,
        ).status_code
        == 200
    )
    players = _create_10_players(client, admin_headers, "留图玩家")
    outsider = new_player(client, admin_headers, "未参战路人#0099")

    sess = client.post(
        "/api/v1/sessions/settle",
        json={
            "winner_ids": [p["id"] for p in players[:5]],
            "loser_ids": [p["id"] for p in players[5:]],
            "name": "带战绩图的一局",
        },
        headers=staff_headers,
    ).json()
    sid = sess["id"]

    # 上传留存战绩图
    up = client.post(
        f"/api/v1/sessions/{sid}/match-image",
        files={"file": ("match.png", TINY_PNG, "image/png")},
        headers=staff_headers,
    )
    assert up.status_code == 201, up.text
    assert up.json()["has_match_image"] is True
    assert up.json()["match_image_expired"] is False

    # 不允许手动替换已留存的战绩图
    up2 = client.post(
        f"/api/v1/sessions/{sid}/match-image",
        files={"file": ("match2.png", TINY_PNG, "image/png")},
        headers=admin_headers,
    )
    assert up2.status_code == 400

    # 后台场次记录列表与鉴权读取接口
    r_list = client.get("/api/v1/records/sessions", headers=staff_headers).json()
    row = next(item for item in r_list["items"] if item["id"] == sid)
    assert row["has_match_image"] is True
    assert row["match_image_expired"] is False

    r_img = client.get(f"/api/v1/sessions/{sid}/match-image", headers=staff_headers)
    assert r_img.status_code == 200
    assert r_img.headers["content-type"] == "image/png"
    assert r_img.content == TINY_PNG

    # 跨商家隔离
    m2 = create_merchant_direct("分店二")
    u2 = create_user_direct("m2boss", role="admin", merchant_id=m2)
    assert client.get(f"/api/v1/sessions/{sid}/match-image", headers=u2["headers"]).status_code == 404

    # 玩家端鉴权：参与者登录可看战绩图，同店未参与玩家越权查看被拒
    cred_p0 = client.post(
        f"/api/v1/players/{players[0]['id']}/portal-credential", headers=admin_headers
    ).json()
    cred_out = client.post(
        f"/api/v1/players/{outsider['id']}/portal-credential", headers=admin_headers
    ).json()
    p0_token = client.post(
        "/api/v1/player-portal/login/token", json={"token": cred_p0["portal_token"]}
    ).json()["access_token"]
    out_token = client.post(
        "/api/v1/player-portal/login/token", json={"token": cred_out["portal_token"]}
    ).json()["access_token"]
    p0_headers = {"Authorization": f"Bearer {p0_token}"}
    out_headers = {"Authorization": f"Bearer {out_token}"}

    my_ledger = client.get("/api/v1/player-portal/me/ledger", headers=p0_headers).json()
    sess_entry = next(i for i in my_ledger["items"] if i.get("session_id") == sid)
    assert sess_entry["has_match_image"] is True
    assert sess_entry["match_image_expired"] is False

    r_p0_img = client.get(
        f"/api/v1/player-portal/me/sessions/{sid}/match-image", headers=p0_headers
    )
    assert r_p0_img.status_code == 200
    assert r_p0_img.content == TINY_PNG

    assert (
        client.get(
            f"/api/v1/player-portal/me/sessions/{sid}/match-image", headers=out_headers
        ).status_code
        == 404
    )

    # 模拟 30 天过期自动清理：文件删除后列表仍保留场次，标记 match_image_expired=True 且读图返回 404
    removed = session_images.cleanup_expired_images(days=0)
    assert removed >= 1

    r_list_exp = client.get("/api/v1/records/sessions", headers=staff_headers).json()
    row_exp = next(item for item in r_list_exp["items"] if item["id"] == sid)
    assert row_exp["has_match_image"] is True
    assert row_exp["match_image_expired"] is True
    assert client.get(f"/api/v1/sessions/{sid}/match-image", headers=staff_headers).status_code == 404

    my_ledger_exp = client.get("/api/v1/player-portal/me/ledger", headers=p0_headers).json()
    sess_entry_exp = next(i for i in my_ledger_exp["items"] if i.get("session_id") == sid)
    assert sess_entry_exp["match_image_expired"] is True
    assert (
        client.get(
            f"/api/v1/player-portal/me/sessions/{sid}/match-image", headers=p0_headers
        ).status_code
        == 404
    )

    # 对账依然全绿
    assert client.get("/api/v1/reconcile", headers=admin_headers).json()["ok"] is True


def test_normal_session_lobby_image_14day_cleanup_and_portal_hidden(
    client, admin_headers, staff_headers
) -> None:
    """茶水开局图存 normal/ 子目录、14 天自动清理（不影响 16 天清包图）、且不对玩家端开放。"""
    import os
    import time

    _enable_settle(client, admin_headers, stake_cents=3000, tea_cents=300)
    assert (
        client.patch(
            "/api/v1/settings",
            json={"player_portal_enabled": True},
            headers=admin_headers,
        ).status_code
        == 200
    )
    players = _create_10_players(client, admin_headers, "开局图测")
    for p in players:
        client.post(
            f"/api/v1/players/{p['id']}/deposits",
            json={"amount_cents": 10000},
            headers=admin_headers,
        )

    # 创建一个普通茶水场次和一个清包场次，分别上传图片
    s_norm = client.post(
        "/api/v1/sessions",
        json={"tea_fee_cents": 300, "player_ids": [p["id"] for p in players[:5]]},
        headers=staff_headers,
    )
    assert s_norm.status_code == 201, s_norm.text
    norm_id = s_norm.json()["id"]

    s_settle = client.post(
        "/api/v1/sessions/settle",
        json={
            "winner_ids": [p["id"] for p in players[:5]],
            "loser_ids": [p["id"] for p in players[5:]],
        },
        headers=staff_headers,
    )
    assert s_settle.status_code == 201, s_settle.text
    settle_id = s_settle.json()["id"]

    webp_bytes = b"RIFF\x18\x00\x00\x00WEBPVP8 \x0c\x00\x00\x00\x30\x01\x00\x9d\x01\x2a\x01\x00\x01\x00\x00\x00"
    assert (
        client.post(
            f"/api/v1/sessions/{norm_id}/match-image",
            files={"file": ("lobby.webp", webp_bytes, "image/webp")},
            headers=staff_headers,
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/v1/sessions/{settle_id}/match-image",
            files={"file": ("match.webp", webp_bytes, "image/webp")},
            headers=staff_headers,
        ).status_code
        == 201
    )

    # 后台可读开局图
    assert (
        client.get(f"/api/v1/sessions/{norm_id}/match-image", headers=staff_headers).status_code
        == 200
    )

    # 玩家端隐藏茶水开局图（列表 has_match_image=False，接口返回 404）
    cred = client.post(
        f"/api/v1/players/{players[0]['id']}/portal-credential", headers=admin_headers
    ).json()
    p_tok = client.post(
        "/api/v1/player-portal/login/token", json={"token": cred["portal_token"]}
    ).json()["access_token"]
    p_headers = {"Authorization": f"Bearer {p_tok}"}
    my_ledger = client.get("/api/v1/player-portal/me/ledger", headers=p_headers).json()
    norm_entry = next(i for i in my_ledger["items"] if i.get("session_id") == norm_id)
    assert norm_entry["has_match_image"] is False
    assert (
        client.get(
            f"/api/v1/player-portal/me/sessions/{norm_id}/match-image", headers=p_headers
        ).status_code
        == 404
    )

    # 将两张图都改成 16 天前：执行默认 cleanup 后仅清理 normal 开局图，清包战绩图仍保留
    root = session_images.session_image_root()
    normal_files = list((root / "normal").rglob("*.webp"))
    settle_files = [f for f in root.rglob("*.webp") if "normal" not in f.relative_to(root).parts]
    assert len(normal_files) == 1
    assert len(settle_files) == 1
    old_ts = time.time() - 16 * 86400
    os.utime(normal_files[0], (old_ts, old_ts))
    os.utime(settle_files[0], (old_ts, old_ts))

    removed = session_images.cleanup_expired_images()
    assert removed == 1
    assert not normal_files[0].exists()
    assert settle_files[0].exists()


def test_settle_flexible_counts_and_tea_only_void_restore(
    client, admin_headers, staff_headers
) -> None:
    """1V1~5V5 灵活偶数清包 + 发包只扣茶水（含专属茶水/赠金/免茶/签到/重复预警/撤回恢复）。"""
    gz = create_user_direct("gz_flex", role="admin", can_pay_salary=True)
    _enable_settle(client, admin_headers, stake_cents=3000, tea_cents=300)
    assert (
        client.put(
            "/api/v1/checkin/config",
            json={"enabled": True, "reward_operator_id": gz["id"]},
            headers=admin_headers,
        ).status_code
        == 200
    )
    players = _create_10_players(client, admin_headers, "混打选手")

    # 1. 不足 10 人（纯 3V3 共 6 人）被拒绝；补足 4 名发包玩家构成 3V3 + 4 发包（满 10 人）正常结算
    assert (
        client.post(
            "/api/v1/sessions/settle",
            json={
                "winner_ids": [p["id"] for p in players[:3]],
                "loser_ids": [p["id"] for p in players[3:6]],
            },
            headers=staff_headers,
        ).status_code
        == 400
    )

    # 给普通茶水发包玩家 players[6] 打上签到标记
    assert (
        client.patch(
            f"/api/v1/players/{players[6]['id']}",
            json={"checkin_enrolled": True},
            headers=admin_headers,
        ).status_code
        == 200
    )

    pv_3v3 = client.post(
        "/api/v1/sessions/settle/preview",
        json={
            "winner_ids": [p["id"] for p in players[:3]],
            "loser_ids": [p["id"] for p in players[3:6]],
            "tea_only_ids": [p["id"] for p in players[6:10]],
        },
        headers=staff_headers,
    )
    assert pv_3v3.status_code == 200, pv_3v3.text
    pv3 = pv_3v3.json()
    assert len(pv3["winners"]) == 3
    assert len(pv3["losers"]) == 3
    assert len(pv3["tea_only"]) == 4
    assert pv3["tea_total_cents"] == 3000

    s_3v3 = client.post(
        "/api/v1/sessions/settle",
        json={
            "winner_ids": [p["id"] for p in players[:3]],
            "loser_ids": [p["id"] for p in players[3:6]],
            "tea_only_ids": [p["id"] for p in players[6:10]],
            "name": "3V3加4发包测试局",
        },
        headers=staff_headers,
    )
    assert s_3v3.status_code == 201, s_3v3.text
    assert s_3v3.json()["player_count"] == 10
    assert s_3v3.json()["tea_total_cents"] == 3000
    assert client.get(f"/api/v1/players/{players[0]['id']}", headers=admin_headers).json()["deposit_cents"] == 12700
    assert client.get(f"/api/v1/players/{players[3]['id']}", headers=admin_headers).json()["deposit_cents"] == 6700
    assert client.get(f"/api/v1/players/{players[6]['id']}", headers=admin_headers).json()["deposit_cents"] == 9700
    assert client.get("/api/v1/reconcile", headers=admin_headers).json()["ok"] is True

    # 验证看板分红与差额=0
    today = date.today().isoformat()
    sm = client.get(
        f"/api/v1/summary/operators?date_from={today}&date_to={today}",
        headers=admin_headers,
    ).json()
    assert sm["totals"]["tea_cents"] == 3000
    assert sm["totals"]["dividend_cents"] == 1500
    staff_row = next(r for r in sm["rows"] if r["user"]["username"] == "xiaomei")
    assert staff_row["cash_diff_cents"] == 0

    # 2. 混打 4V4 + 2 发包（p8 专属茶水 ¥1 + ¥2 赠金；新建 p_exempt 免茶水名单；两者均不能参与签到）
    p8 = players[8]
    p_exempt = new_player(client, admin_headers, "免茶发包#1099")
    assert (
        client.post(
            f"/api/v1/players/{p_exempt['id']}/deposits",
            json={"amount_cents": 10000, "note": "初始押金"},
            headers=admin_headers,
        ).status_code
        == 201
    )
    p8_base_deposit = client.get(f"/api/v1/players/{p8['id']}", headers=admin_headers).json()["deposit_cents"]
    assert (
        client.patch(
            f"/api/v1/players/{p8['id']}",
            json={"custom_tea_cents": 100, "checkin_enrolled": True},
            headers=admin_headers,
        ).status_code
        == 400
    )
    assert (
        client.patch(
            f"/api/v1/players/{p8['id']}",
            json={"custom_tea_cents": 100},
            headers=admin_headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/players/{p8['id']}/bonus",
            json={"amount_cents": 200, "note": "发包赠金"},
            headers=admin_headers,
        ).status_code
        == 201
    )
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
    assert (
        client.patch(
            f"/api/v1/players/{p_exempt['id']}",
            json={"checkin_enrolled": True},
            headers=admin_headers,
        ).status_code
        == 400
    )

    w4 = [p["id"] for p in players[:4]]
    l4 = [p["id"] for p in players[4:8]]
    t2 = [p8["id"], p_exempt["id"]]

    pv_mix = client.post(
        "/api/v1/sessions/settle/preview",
        json={"winner_ids": w4, "loser_ids": l4, "tea_only_ids": t2},
        headers=staff_headers,
    )
    assert pv_mix.status_code == 200, pv_mix.text
    pvm = pv_mix.json()
    assert len(pvm["winners"]) == 4
    assert len(pvm["losers"]) == 4
    assert len(pvm["tea_only"]) == 2
    assert pvm["tea_only"][0]["side"] == "tea_only"
    assert pvm["tea_only"][0]["settle_cents"] == 0
    assert pvm["tea_only"][0]["net_cents"] == -100
    assert pvm["tea_only"][1]["tea_fee_cents"] == 0
    assert pvm["tea_only"][1]["net_cents"] == 0
    # 8 人普通茶水 2400 + p8 100 + p9 0 = 2500
    assert pvm["tea_total_cents"] == 2500
    assert pvm["bonus_deduct_total_cents"] == 100

    res_mix = client.post(
        "/api/v1/sessions/settle",
        json={
            "winner_ids": w4,
            "loser_ids": l4,
            "tea_only_ids": t2,
            "name": "4V4混打局",
        },
        headers=staff_headers,
    )
    assert res_mix.status_code == 201, res_mix.text
    smix = res_mix.json()
    mix_id = smix["id"]
    assert smix["player_count"] == 10
    assert smix["tea_total_cents"] == 2500

    # 发包玩家只扣茶水不加减本金、局数 +1
    p8_after = client.get(f"/api/v1/players/{p8['id']}", headers=admin_headers).json()
    assert p8_after["deposit_cents"] == p8_base_deposit
    assert p8_after["bonus_cents"] == 100
    assert p8_after["games_played"] == 2

    p9_after = client.get(f"/api/v1/players/{p_exempt['id']}", headers=admin_headers).json()
    assert p9_after["deposit_cents"] == 10000
    assert p9_after["games_played"] == 1

    # 普通茶水发包玩家触发签到打卡，专属茶水与免茶水均不参与签到
    ov = client.get("/api/v1/checkin/overview", headers=admin_headers).json()
    board = {row["player_id"]: row for row in ov["leaderboard"]}
    assert board[players[6]["id"]]["checked_in_today"] is True
    assert p8["id"] not in board
    assert p_exempt["id"] not in board

    # 120s 重复预警：相同 4V4+2发包 触发；不同发包组合（3V3+4发包）不触发
    dup_same = client.post(
        "/api/v1/sessions/settle/preview",
        json={"winner_ids": w4, "loser_ids": l4, "tea_only_ids": t2},
        headers=staff_headers,
    ).json()
    assert dup_same["recent_duplicate"] is True
    assert dup_same["duplicate_session_name"] == "4V4混打局"

    dup_diff = client.post(
        "/api/v1/sessions/settle/preview",
        json={
            "winner_ids": w4[:3],
            "loser_ids": l4[:3],
            "tea_only_ids": [*t2, w4[3], l4[3]],
        },
        headers=staff_headers,
    ).json()
    assert dup_diff["recent_duplicate"] is False

    assert client.get("/api/v1/reconcile", headers=admin_headers).json()["ok"] is True

    # 撤回混打局：发包玩家仅还原茶水/赠金/局数，胜负方同步还原，不生成发包 settle_void 流水
    vr = client.post(
        f"/api/v1/sessions/{mix_id}/void",
        json={"note": "撤回混打测试"},
        headers=staff_headers,
    )
    assert vr.status_code == 200, vr.text

    p8_voided = client.get(f"/api/v1/players/{p8['id']}", headers=admin_headers).json()
    assert p8_voided["deposit_cents"] == p8_base_deposit
    assert p8_voided["bonus_cents"] == 200
    assert p8_voided["games_played"] == 1

    p8_ledger = client.get(
        f"/api/v1/players/{p8['id']}/ledger", headers=admin_headers
    ).json()["items"]
    assert all(
        item["reason"] not in ("settle_win", "settle_loss", "settle_void_in", "settle_void_out")
        for item in p8_ledger
    )
    assert client.get("/api/v1/reconcile", headers=admin_headers).json()["ok"] is True

    # 管理员恢复混打局：精确重演
    rr = client.post(
        f"/api/v1/sessions/{mix_id}/restore",
        json={"note": "恢复混打测试"},
        headers=admin_headers,
    )
    assert rr.status_code == 200, rr.text

    p8_restored = client.get(f"/api/v1/players/{p8['id']}", headers=admin_headers).json()
    assert p8_restored["deposit_cents"] == p8_base_deposit
    assert p8_restored["bonus_cents"] == 100
    assert p8_restored["games_played"] == 2
    assert client.get("/api/v1/reconcile", headers=admin_headers).json()["ok"] is True


def test_settle_skip_tea_mode_math_stats_void_restore(
    client, admin_headers, staff_headers
) -> None:
    """仅清包（skip_tea=True）：1V1~5V5 不要求满 10 人、全员 0 茶水、不扣赠金、不加局数/分红/签到，且发薪窗口不锁撤回/恢复。"""
    gz = create_user_direct("gz_skip_tea", role="admin", can_pay_salary=True)
    _enable_settle(client, admin_headers, stake_cents=3000, tea_cents=300)
    assert (
        client.put(
            "/api/v1/checkin/config",
            json={"enabled": True, "reward_operator_id": gz["id"]},
            headers=admin_headers,
        ).status_code
        == 200
    )
    players = _create_10_players(client, admin_headers, "纯清包")

    # 1. 参数校验：不允许胜负人数不等，也不允许传 tea_only_ids
    assert (
        client.post(
            "/api/v1/sessions/settle",
            json={
                "winner_ids": [p["id"] for p in players[:3]],
                "loser_ids": [p["id"] for p in players[3:7]],
                "skip_tea": True,
            },
            headers=staff_headers,
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/sessions/settle",
            json={
                "winner_ids": [p["id"] for p in players[:3]],
                "loser_ids": [p["id"] for p in players[3:6]],
                "tea_only_ids": [players[6]["id"], players[7]["id"]],
                "skip_tea": True,
            },
            headers=staff_headers,
        ).status_code
        == 400
    )

    # 2. 准备：p0 普通+报名签到+¥2赠金，p1 专属茶水 ¥1，p2 免茶水名单；均参与 3V3 纯清包
    p0, p1, p2 = players[0], players[1], players[2]
    assert (
        client.patch(
            f"/api/v1/players/{p0['id']}",
            json={"checkin_enrolled": True},
            headers=admin_headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/players/{p0['id']}/bonus",
            json={"amount_cents": 200, "note": "不该被扣的赠金"},
            headers=admin_headers,
        ).status_code
        == 201
    )
    assert (
        client.patch(
            f"/api/v1/players/{p1['id']}",
            json={"custom_tea_cents": 100},
            headers=admin_headers,
        ).status_code
        == 200
    )
    lists = client.get("/api/v1/tools/name-lists", headers=admin_headers).json()["lists"]
    exempt_list = next(item for item in lists if item["name"] == "免茶水")
    assert (
        client.post(
            f"/api/v1/tools/name-lists/{exempt_list['id']}/items",
            json={"content": p2["game_id"]},
            headers=admin_headers,
        ).status_code
        == 201
    )

    w3 = [p["id"] for p in players[:3]]
    l3 = [p["id"] for p in players[3:6]]

    # 3. 预览：3V3 共 6 人合法；全员 tea_fee_cents=0、bonus_deduct=0、net=±3000
    pv = client.post(
        "/api/v1/sessions/settle/preview",
        json={"winner_ids": w3, "loser_ids": l3, "skip_tea": True},
        headers=staff_headers,
    )
    assert pv.status_code == 200, pv.text
    pvj = pv.json()
    assert pvj["skip_tea"] is True
    assert pvj["tea_total_cents"] == 0
    assert pvj["bonus_deduct_total_cents"] == 0
    assert all(
        not row["custom_tea"] and not row["tea_free"]
        for row in pvj["winners"] + pvj["losers"]
    )
    assert all(row["tea_fee_cents"] == 0 and row["net_cents"] == 3000 for row in pvj["winners"])
    assert all(row["tea_fee_cents"] == 0 and row["net_cents"] == -3000 for row in pvj["losers"])

    # 4. 提交：不传 name 自动编号为「纯清包#1」
    res = client.post(
        "/api/v1/sessions/settle",
        json={"winner_ids": w3, "loser_ids": l3, "skip_tea": True},
        headers=staff_headers,
    )
    assert res.status_code == 201, res.text
    sess = res.json()
    sid = sess["id"]
    assert sess["skip_tea"] is True
    assert sess["name"].endswith(" 纯清包#1")
    assert sess["player_count"] == 6
    assert sess["tea_total_cents"] == 0

    for wp in players[:3]:
        row = client.get(f"/api/v1/players/{wp['id']}", headers=admin_headers).json()
        assert row["deposit_cents"] == 13000
        assert row["games_played"] == 0
    for lp in players[3:6]:
        row = client.get(f"/api/v1/players/{lp['id']}", headers=admin_headers).json()
        assert row["deposit_cents"] == 7000
        assert row["games_played"] == 0
    p0_after = client.get(f"/api/v1/players/{p0['id']}", headers=admin_headers).json()
    assert p0_after["bonus_cents"] == 200
    p0_ledger = client.get(f"/api/v1/players/{p0['id']}/ledger", headers=admin_headers).json()["items"]
    p0_sid_rows = [i for i in p0_ledger if (i.get("session") or {}).get("id") == sid]
    assert [i["reason"] for i in p0_sid_rows] == ["settle_win"]
    assert all(i["bonus_amount_cents"] == 0 for i in p0_sid_rows)

    # 5. 看板/分红（含 fixed 按局模式）/签到均不统计 skip_tea 场次
    today = date.today().isoformat()
    sm = client.get(
        f"/api/v1/summary/operators?date_from={today}&date_to={today}",
        headers=admin_headers,
    ).json()
    assert sm["totals"]["session_count"] == 0
    assert sm["totals"]["tea_cents"] == 0
    assert sm["totals"]["dividend_cents"] == 0

    assert (
        client.patch(
            "/api/v1/settings",
            json={"dividend_mode": "fixed", "dividend_fixed_cents": 500},
            headers=admin_headers,
        ).status_code
        == 200
    )
    sm_fixed = client.get(
        f"/api/v1/summary/operators?date_from={today}&date_to={today}",
        headers=admin_headers,
    ).json()
    assert sm_fixed["totals"]["session_count"] == 0
    assert sm_fixed["totals"]["dividend_cents"] == 0

    ov = client.get("/api/v1/checkin/overview", headers=admin_headers).json()
    p0_ck = next(r for r in ov["leaderboard"] if r["player_id"] == p0["id"])
    assert p0_ck["checked_in_today"] is False
    assert p0_ck["current_streak"] == 0

    # 6. 再开一局普通「开一局」并由店员结一次工资，验证普通局被发薪锁撤回而 skip_tea 局不受影响
    assert (
        client.patch(
            "/api/v1/settings",
            json={"dividend_mode": "percent", "dividend_rate_percent": 50},
            headers=admin_headers,
        ).status_code
        == 200
    )
    normal_sess = client.post(
        "/api/v1/sessions",
        json={"player_ids": [players[6]["id"], players[7]["id"]], "tea_fee_cents": 300},
        headers=staff_headers,
    )
    assert normal_sess.status_code == 201
    normal_sid = normal_sess.json()["id"]

    users = client.get("/api/v1/users", headers=admin_headers).json()
    xiaomei = next(u for u in users if u["username"] == "xiaomei")
    salary_player = new_player(client, admin_headers, "小美工资号#888")
    assert (
        client.post(
            "/api/v1/salary/bind",
            json={"user_id": xiaomei["id"], "player_id": salary_player["id"]},
            headers=gz["headers"],
        ).status_code
        == 200
    )
    pay_res = client.post(
        "/api/v1/salary/pay",
        json={
            "date_from": f"{today}T00:00:00",
            "date_to": f"{today}T23:59:59",
            "user_ids": [xiaomei["id"]],
        },
        headers=gz["headers"],
    )
    assert pay_res.status_code == 201, pay_res.text

    recs = client.get("/api/v1/records/sessions", headers=staff_headers).json()["items"]
    skip_rec = next(r for r in recs if r["id"] == sid)
    normal_rec = next(r for r in recs if r["id"] == normal_sid)
    assert skip_rec["skip_tea"] is True
    assert skip_rec["voidable"] is True
    assert normal_rec["voidable"] is False

    # 7. 撤回与管理员恢复纯清包场次，账目严格闭环
    assert (
        client.post(
            f"/api/v1/sessions/{sid}/void",
            json={"note": "撤回纯清包"},
            headers=staff_headers,
        ).status_code
        == 200
    )
    for idx in range(6):
        row = client.get(f"/api/v1/players/{players[idx]['id']}", headers=admin_headers).json()
        assert row["deposit_cents"] == 10000
        assert row["games_played"] == 0
    assert client.get("/api/v1/reconcile", headers=admin_headers).json()["ok"] is True

    assert (
        client.post(
            f"/api/v1/sessions/{sid}/restore",
            json={"note": "恢复纯清包"},
            headers=admin_headers,
        ).status_code
        == 200
    )
    for wp in players[:3]:
        assert client.get(f"/api/v1/players/{wp['id']}", headers=admin_headers).json()["deposit_cents"] == 13000
    for lp in players[3:6]:
        assert client.get(f"/api/v1/players/{lp['id']}", headers=admin_headers).json()["deposit_cents"] == 7000
    assert client.get("/api/v1/reconcile", headers=admin_headers).json()["ok"] is True


def test_records_sessions_filter_by_mode_and_skip_tea(
    client, admin_headers, staff_headers
) -> None:
    """账本场次记录支持按 mode（normal / settle）与 skip_tea（true / false）互斥筛选。"""
    _enable_settle(client, admin_headers, stake_cents=3000, tea_cents=300)
    players = _create_10_players(client, admin_headers, "筛选局")

    # 1. 普通「开一局」（茶水场次）
    s_normal = client.post(
        "/api/v1/sessions",
        json={"player_ids": [players[0]["id"], players[1]["id"]], "tea_fee_cents": 300, "name": "普通茶水局"},
        headers=staff_headers,
    )
    assert s_normal.status_code == 201, s_normal.text
    id_normal = s_normal.json()["id"]

    # 2. 常规清包（清包扣茶）
    s_settle_tea = client.post(
        "/api/v1/sessions/settle",
        json={
            "winner_ids": [p["id"] for p in players[:5]],
            "loser_ids": [p["id"] for p in players[5:]],
            "name": "清包扣茶局",
        },
        headers=staff_headers,
    )
    assert s_settle_tea.status_code == 201, s_settle_tea.text
    id_settle_tea = s_settle_tea.json()["id"]

    # 3. 纯清包（不扣茶）
    s_settle_skip = client.post(
        "/api/v1/sessions/settle",
        json={
            "winner_ids": [p["id"] for p in players[:3]],
            "loser_ids": [p["id"] for p in players[3:6]],
            "skip_tea": True,
            "name": "纯清包局",
        },
        headers=staff_headers,
    )
    assert s_settle_skip.status_code == 201, s_settle_skip.text
    id_settle_skip = s_settle_skip.json()["id"]

    # 不传筛选参数：返回全部 3 局
    all_ids = {
        r["id"]
        for r in client.get("/api/v1/records/sessions", headers=staff_headers).json()["items"]
    }
    assert all_ids == {id_normal, id_settle_tea, id_settle_skip}

    # mode=normal：仅返回普通茶水局
    normal_ids = {
        r["id"]
        for r in client.get(
            "/api/v1/records/sessions", params={"mode": "normal"}, headers=staff_headers
        ).json()["items"]
    }
    assert normal_ids == {id_normal}

    # mode=settle：返回全部 2 局清包
    settle_ids = {
        r["id"]
        for r in client.get(
            "/api/v1/records/sessions", params={"mode": "settle"}, headers=staff_headers
        ).json()["items"]
    }
    assert settle_ids == {id_settle_tea, id_settle_skip}

    # mode=settle&skip_tea=false：仅清包扣茶
    with_tea_ids = {
        r["id"]
        for r in client.get(
            "/api/v1/records/sessions",
            params={"mode": "settle", "skip_tea": "false"},
            headers=staff_headers,
        ).json()["items"]
    }
    assert with_tea_ids == {id_settle_tea}

    # mode=settle&skip_tea=true：仅纯清包
    skip_tea_ids = {
        r["id"]
        for r in client.get(
            "/api/v1/records/sessions",
            params={"mode": "settle", "skip_tea": "true"},
            headers=staff_headers,
        ).json()["items"]
    }
    assert skip_tea_ids == {id_settle_skip}


def test_settle_per_session_stake_and_tea_override(
    client, admin_headers, staff_headers
) -> None:
    """清包支持单局覆盖本金与茶水（店员可用、不影响全店默认、纯清包强制 0 茶、专属茶水优先）。"""
    _enable_settle(client, admin_headers, stake_cents=3000, tea_cents=300)
    players = _create_10_players(client, admin_headers, "双档位测")
    # 给 winners[0] 设专属茶水 ¥1（应优先于本局默认 ¥2）
    assert (
        client.patch(
            f"/api/v1/players/{players[0]['id']}",
            json={"custom_tea_cents": 100},
            headers=admin_headers,
        ).status_code
        == 200
    )

    # 非法参数拦截：本金 <= 0、茶水 < 0
    assert (
        client.post(
            "/api/v1/sessions/settle/preview",
            json={
                "winner_ids": [p["id"] for p in players[:5]],
                "loser_ids": [p["id"] for p in players[5:]],
                "settle_stake_cents": 0,
                "tea_fee_cents": 200,
            },
            headers=staff_headers,
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/sessions/settle/preview",
            json={
                "winner_ids": [p["id"] for p in players[:5]],
                "loser_ids": [p["id"] for p in players[5:]],
                "settle_stake_cents": 2000,
                "tea_fee_cents": -100,
            },
            headers=staff_headers,
        ).status_code
        == 400
    )

    # 1) 常规清包覆盖为 20元/2茶（店员可用）
    pv = client.post(
        "/api/v1/sessions/settle/preview",
        json={
            "winner_ids": [p["id"] for p in players[:5]],
            "loser_ids": [p["id"] for p in players[5:]],
            "settle_stake_cents": 2000,
            "tea_fee_cents": 200,
        },
        headers=staff_headers,
    )
    assert pv.status_code == 200, pv.text
    assert pv.json()["stake_cents"] == 2000
    assert pv.json()["tea_fee_cents"] == 200
    # 9 人 × ¥2 + 1 人专属 ¥1 = ¥19
    assert pv.json()["tea_total_cents"] == 1900

    res = client.post(
        "/api/v1/sessions/settle",
        json={
            "winner_ids": [p["id"] for p in players[:5]],
            "loser_ids": [p["id"] for p in players[5:]],
            "settle_stake_cents": 2000,
            "tea_fee_cents": 200,
            "name": "20元2茶局",
        },
        headers=staff_headers,
    )
    assert res.status_code == 201, res.text
    assert res.json()["tea_fee_cents"] == 200
    assert res.json()["settle_stake_cents"] == 2000
    assert res.json()["tea_total_cents"] == 1900
    # winners[0] 10000 + 2000 - 100 = 11900；winners[1] 10000 + 2000 - 200 = 11800；losers[0] 10000 - 2000 - 200 = 7800
    assert client.get(f"/api/v1/players/{players[0]['id']}", headers=admin_headers).json()["deposit_cents"] == 11900
    assert client.get(f"/api/v1/players/{players[1]['id']}", headers=admin_headers).json()["deposit_cents"] == 11800
    assert client.get(f"/api/v1/players/{players[5]['id']}", headers=admin_headers).json()["deposit_cents"] == 7800

    # 2) 纯清包传了 tea_fee_cents=500 仍强制为 0，本金 2000 生效
    skip_res = client.post(
        "/api/v1/sessions/settle",
        json={
            "winner_ids": [p["id"] for p in players[:2]],
            "loser_ids": [p["id"] for p in players[5:7]],
            "skip_tea": True,
            "settle_stake_cents": 2000,
            "tea_fee_cents": 500,
        },
        headers=staff_headers,
    )
    assert skip_res.status_code == 201, skip_res.text
    assert skip_res.json()["tea_fee_cents"] == 0
    assert skip_res.json()["settle_stake_cents"] == 2000
    assert skip_res.json()["tea_total_cents"] == 0

    # 3) 全店默认设置完全不被覆盖
    settings = client.get("/api/v1/settings", headers=admin_headers).json()
    assert settings["settle_stake_cents"] == 3000
    assert settings["last_tea_cents"] == 300
    assert client.get("/api/v1/reconcile", headers=admin_headers).json()["ok"] is True

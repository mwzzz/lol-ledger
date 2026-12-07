"""玩家库：默认值、排序、筛选、软删除。"""

from __future__ import annotations

from io import BytesIO

from openpyxl import load_workbook
from sqlalchemy import text

from app import db as dbmod


def new_player(client, headers, game_id: str, **extra) -> dict:
    payload = {"game_id": game_id, **extra}
    response = client.post("/api/v1/players", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def add_money(client, headers, player_id: int, cents: int) -> None:
    response = client.post(
        f"/api/v1/players/{player_id}/deposits",
        json={"amount_cents": cents},
        headers=headers,
    )
    assert response.status_code == 201, response.text


def test_create_player_defaults(client, admin_headers, admin) -> None:
    body = new_player(client, admin_headers, "等风息y", account="ceb1", remark="老客")
    assert body["deposit_cents"] == 0
    assert body["games_played"] == 0
    assert body["deposit_level"] == "low"
    assert body["creator"]["id"] == admin["id"]
    assert body["account"] == "ceb1"
    assert body["remark"] == "老客"


def test_duplicate_game_id_rejected(client, admin_headers) -> None:
    new_player(client, admin_headers, "Alone")
    again = client.post("/api/v1/players", json={"game_id": "Alone"}, headers=admin_headers)
    assert again.status_code == 400
    assert "已存在" in again.json()["detail"]


def test_game_id_validation(client, admin_headers) -> None:
    for bad in ["", "a\nb", "x" * 65]:
        response = client.post(
            "/api/v1/players", json={"game_id": bad}, headers=admin_headers
        )
        assert response.status_code in (400, 422), bad


def test_sort_by_games_played_then_game_id_text(client, admin_headers) -> None:
    ids = {}
    for name in ["10", "2", "a"]:
        ids[name] = new_player(client, admin_headers, name)["id"]
    with dbmod.write_session() as session:
        session.execute(
            text("UPDATE players SET games_played = 2 WHERE id IN (:a, :b)"),
            {"a": ids["10"], "b": ids["2"]},
        )
        session.execute(
            text("UPDATE players SET games_played = 5 WHERE id = :a"), {"a": ids["a"]}
        )

    body = client.get(
        "/api/v1/players", params={"sort": "games_played_desc"}, headers=admin_headers
    ).json()
    assert [item["game_id"] for item in body["items"]] == ["a", "10", "2"]


def test_sort_by_deposit_desc(client, admin_headers) -> None:
    low = new_player(client, admin_headers, "low")
    high = new_player(client, admin_headers, "high")
    zero = new_player(client, admin_headers, "zero")
    add_money(client, admin_headers, low["id"], 10000)
    add_money(client, admin_headers, high["id"], 50000)

    body = client.get(
        "/api/v1/players", params={"sort": "deposit_desc"}, headers=admin_headers
    ).json()
    assert [item["id"] for item in body["items"]] == [high["id"], low["id"], zero["id"]]


def test_filter_by_deposit_level(client, admin_headers) -> None:
    cases = [
        ("neg", -1, "low"),
        ("almost", 2999, "low"),
        ("thirty", 3000, "warn"),
        ("sixty", 6000, "warn"),
        ("over", 6001, "safe"),
    ]
    for name, cents, _ in cases:
        player = new_player(client, admin_headers, name)
        if cents >= 0:
            add_money(client, admin_headers, player["id"], cents)
        else:
            from tests.test_sessions import create_session

            add_money(client, admin_headers, player["id"], 100)
            create_session(client, admin_headers, [player["id"]], tea=101)

    for name, _, level in cases:
        body = client.get(
            "/api/v1/players", params={"level": level, "page_size": 50}, headers=admin_headers
        ).json()
        names = [item["game_id"] for item in body["items"]]
        assert name in names, (name, level, names)


def test_keyword_matches_game_id_account_remark(client, admin_headers) -> None:
    new_player(client, admin_headers, "阿尔法", account="acc-1", remark="备注甲")
    new_player(client, admin_headers, "贝塔", account="acc-2", remark="备注乙")

    for keyword, expected in [
        ("阿尔", "阿尔法"),
        ("acc-2", "贝塔"),
        ("备注甲", "阿尔法"),
    ]:
        body = client.get(
            "/api/v1/players", params={"keyword": keyword}, headers=admin_headers
        ).json()
        assert [item["game_id"] for item in body["items"]] == [expected]


def test_delete_requires_zero_deposit(client, admin_headers) -> None:
    player = new_player(client, admin_headers, "有钱人")
    add_money(client, admin_headers, player["id"], 100)
    blocked = client.delete(f"/api/v1/players/{player['id']}", headers=admin_headers)
    assert blocked.status_code == 400
    assert "押金或赠金不为 0" in blocked.json()["detail"]

    response = client.post(
        f"/api/v1/players/{player['id']}/refunds",
        json={"amount_cents": 100},
        headers=admin_headers,
    )
    assert response.status_code == 201
    deleted = client.delete(f"/api/v1/players/{player['id']}", headers=admin_headers)
    assert deleted.status_code == 204

    listed = client.get("/api/v1/players", headers=admin_headers).json()
    assert player["id"] not in [item["id"] for item in listed["items"]]
    assert client.get(f"/api/v1/players/{player['id']}", headers=admin_headers).status_code == 404


def test_staff_cannot_delete_player(client, admin_headers, staff_headers) -> None:
    player = new_player(client, admin_headers, "待删")
    response = client.delete(f"/api/v1/players/{player['id']}", headers=staff_headers)
    assert response.status_code == 403


def test_deleted_player_ledger_preserved_and_name_reusable(client, admin_headers) -> None:
    player = new_player(client, admin_headers, "循环名")
    add_money(client, admin_headers, player["id"], 500)
    client.post(
        f"/api/v1/players/{player['id']}/refunds",
        json={"amount_cents": 500},
        headers=admin_headers,
    )
    assert client.delete(f"/api/v1/players/{player['id']}", headers=admin_headers).status_code == 204

    with dbmod.read_session() as session:
        count = session.execute(
            text("SELECT COUNT(*) FROM ledger WHERE player_id = :pid"), {"pid": player["id"]}
        ).scalar_one()
    assert count == 2

    again = new_player(client, admin_headers, "循环名")
    assert again["id"] != player["id"]


def test_player_options_excludes_selected(client, admin_headers) -> None:
    first = new_player(client, admin_headers, "甲玩家")
    new_player(client, admin_headers, "乙玩家")
    body = client.get(
        "/api/v1/players/options",
        params={"exclude_ids": str(first["id"])},
        headers=admin_headers,
    ).json()
    assert [item["game_id"] for item in body] == ["乙玩家"]


def test_player_detail_totals(client, admin_headers) -> None:
    player = new_player(client, admin_headers, "统计哥")
    add_money(client, admin_headers, player["id"], 3000)
    client.post(
        f"/api/v1/players/{player['id']}/refunds",
        json={"amount_cents": 1200},
        headers=admin_headers,
    )
    detail = client.get(f"/api/v1/players/{player['id']}", headers=admin_headers).json()
    assert detail["total_in_cents"] == 3000
    assert detail["total_out_cents"] == 1200
    assert detail["deposit_cents"] == 1800
    assert detail["entry_count"] == 2


def test_default_sort_is_deposit_asc(client, admin_headers) -> None:
    """默认按押金升序，欠费的排在最前面。"""
    rich = new_player(client, admin_headers, "有钱哥")
    poor = new_player(client, admin_headers, "欠费哥")
    add_money(client, admin_headers, rich["id"], 5000)
    add_money(client, admin_headers, poor["id"], 100)

    items = client.get("/api/v1/players", headers=admin_headers).json()["items"]
    balances = [item["deposit_cents"] for item in items]
    assert balances == sorted(balances)
    assert items[0]["game_id"] == "欠费哥"


def test_blacklist_flag_create_filter_and_update(client, admin_headers, staff_headers) -> None:
    blocked = new_player(client, admin_headers, "黑名单甲", is_blacklisted=True)
    normal = new_player(client, admin_headers, "正常乙")
    assert blocked["is_blacklisted"] is True
    assert normal["is_blacklisted"] is False

    only_blocked = client.get(
        "/api/v1/players", params={"blacklisted": "true"}, headers=admin_headers
    ).json()["items"]
    assert [item["id"] for item in only_blocked] == [blocked["id"]]

    only_normal = client.get(
        "/api/v1/players", params={"blacklisted": "false"}, headers=admin_headers
    ).json()["items"]
    assert [item["id"] for item in only_normal] == [normal["id"]]

    updated = client.patch(
        f"/api/v1/players/{blocked['id']}",
        json={"is_blacklisted": False},
        headers=staff_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["is_blacklisted"] is False


def test_export_players_xlsx(client, admin_headers, admin_b_headers) -> None:
    paid = new_player(client, admin_headers, "导出甲")
    zero = new_player(client, admin_headers, "导出乙")
    removed = new_player(client, admin_headers, "导出丙")
    add_money(client, admin_headers, paid["id"], 12345)
    assert (
        client.delete(f"/api/v1/players/{removed['id']}", headers=admin_headers).status_code
        == 204
    )
    new_player(client, admin_b_headers, "别家玩家")

    assert client.get("/api/v1/players/export").status_code == 401

    response = client.get("/api/v1/players/export", headers=admin_headers)
    assert response.status_code == 200, response.text
    assert "spreadsheetml" in response.headers["content-type"]
    assert ".xlsx" in response.headers["content-disposition"]

    book = load_workbook(BytesIO(response.content))
    sheet = book.active
    rows = list(sheet.iter_rows(values_only=True))
    assert rows[0] == ("游戏名", "押金(元)")

    values = {row[0]: row[1] for row in rows[1:]}
    assert set(values) == {"导出甲", "导出乙"}
    assert round(values["导出甲"], 2) == 123.45
    assert values["导出乙"] == 0
    assert "导出丙" not in values
    assert "别家玩家" not in values


def test_negative_cash_filter_and_deposit_sum(client, admin_headers) -> None:
    """level=negative 按现金押金 < 0 过滤（即使有赠金覆盖也计入），且返回跨分页现金欠款合计。"""
    p_a = new_player(client, admin_headers, "欠现金甲")["id"]
    p_b = new_player(client, admin_headers, "欠现金有赠金乙")["id"]
    p_c = new_player(client, admin_headers, "欠现金黑名单丙")["id"]
    p_d = new_player(client, admin_headers, "正常正余额丁")["id"]
    add_money(client, admin_headers, p_d, 3000)

    # 先让甲/乙/丙各自扣费成负现金，再标记丙为黑名单并给乙加赠金（总余额正、现金仍负）
    for pid, tea in ((p_a, 2000), (p_b, 1000), (p_c, 500)):
        r = client.post(
            "/api/v1/sessions",
            json={"tea_fee_cents": tea, "player_ids": [pid]},
            headers=admin_headers,
        )
        assert r.status_code == 201, r.text
    assert (
        client.patch(
            f"/api/v1/players/{p_c}",
            json={"is_blacklisted": True},
            headers=admin_headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/players/{p_b}/bonus",
            json={"amount_cents": 1600},
            headers=admin_headers,
        ).status_code
        == 201
    )

    # 跨分页统计：page_size=2 时 total 仍为 3，deposit_sum_cents 为全部 3 人现金和 -3500
    paged = client.get(
        "/api/v1/players",
        params={"level": "negative", "page": 1, "page_size": 2},
        headers=admin_headers,
    ).json()
    assert paged["total"] == 3
    assert len(paged["items"]) == 2
    assert paged["deposit_sum_cents"] == -3500

    # 联动正常玩家过滤
    normal = client.get(
        "/api/v1/players",
        params={"level": "negative", "blacklisted": "false"},
        headers=admin_headers,
    ).json()
    assert normal["total"] == 2
    assert normal["deposit_sum_cents"] == -3000
    assert {item["id"] for item in normal["items"]} == {p_a, p_b}

    # 联动黑名单过滤
    blocked = client.get(
        "/api/v1/players",
        params={"level": "negative", "blacklisted": "true"},
        headers=admin_headers,
    ).json()
    assert blocked["total"] == 1
    assert blocked["deposit_sum_cents"] == -500
    assert [item["id"] for item in blocked["items"]] == [p_c]

    # 联动关键词过滤
    kw = client.get(
        "/api/v1/players",
        params={"level": "negative", "keyword": "赠金"},
        headers=admin_headers,
    ).json()
    assert kw["total"] == 1
    assert kw["deposit_sum_cents"] == -1000
    assert [item["id"] for item in kw["items"]] == [p_b]


def test_custom_tea_fee_admin_only_and_staff_safe_edit(
    client, admin_headers, staff_headers
) -> None:
    """只有管理员能设置或清空玩家专属茶水；店员修改备注不会误清已有专属茶水。"""
    # 店员新增玩家时传 custom_tea_cents 被 403 拦截
    forbidden_create = client.post(
        "/api/v1/players",
        json={"game_id": "店员禁设", "custom_tea_cents": 100},
        headers=staff_headers,
    )
    assert forbidden_create.status_code == 403

    # 管理员新增带专属茶水 0 元的玩家（记局数不扣茶水）
    created = client.post(
        "/api/v1/players",
        json={"game_id": "专属零元", "custom_tea_cents": 0},
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    p0 = created.json()
    assert p0["custom_tea_cents"] == 0

    # 管理员更新专属茶水为 150 分
    upd = client.patch(
        f"/api/v1/players/{p0['id']}",
        json={"custom_tea_cents": 150},
        headers=admin_headers,
    )
    assert upd.status_code == 200
    assert upd.json()["custom_tea_cents"] == 150

    # 店员只改备注不传 custom_tea_cents：允许且保留原专属茶水 150
    staff_edit = client.patch(
        f"/api/v1/players/{p0['id']}",
        json={"remark": "店员补备注"},
        headers=staff_headers,
    )
    assert staff_edit.status_code == 200, staff_edit.text
    assert staff_edit.json()["remark"] == "店员补备注"
    assert staff_edit.json()["custom_tea_cents"] == 150

    # 店员尝试修改或清空 custom_tea_cents 被 403 拦截
    assert (
        client.patch(
            f"/api/v1/players/{p0['id']}",
            json={"custom_tea_cents": 200},
            headers=staff_headers,
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/players/{p0['id']}",
            json={"custom_tea_cents": None},
            headers=staff_headers,
        ).status_code
        == 403
    )

    # 非法负数被 422 拦截
    assert (
        client.patch(
            f"/api/v1/players/{p0['id']}",
            json={"custom_tea_cents": -100},
            headers=admin_headers,
        ).status_code
        == 422
    )

    # 管理员传 null 清空专属茶水，恢复跟随本局默认
    cleared = client.patch(
        f"/api/v1/players/{p0['id']}",
        json={"custom_tea_cents": None},
        headers=admin_headers,
    )
    assert cleared.status_code == 200
    assert cleared.json()["custom_tea_cents"] is None

"""频道收支：管理员权限隔离、期初结余、手动收支/编辑/作废、凭证图片上传与发工资联动。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tests.conftest import create_merchant_direct, create_user_direct
from tests.test_players import new_player
from tests.test_sessions import create_session

CN = timezone(timedelta(hours=8))
TODAY = datetime.now(CN).date().isoformat()
YESTERDAY = (datetime.now(CN).date() - timedelta(days=1)).isoformat()

PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00"
    b"\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
)


def test_admin_only_permissions(client, admin_headers, staff_headers, superadmin_headers) -> None:
    created = client.post(
        "/api/v1/channel-finance/entries",
        json={
            "kind": "expense",
            "amount_cents": 5000,
            "occurred_on": TODAY,
            "reason": "买奖品",
        },
        headers=admin_headers,
    )
    assert created.status_code == 201
    entry_id = created.json()["id"]

    voucher = client.post(
        f"/api/v1/channel-finance/entries/{entry_id}/vouchers",
        files={"file": ("proof.png", PNG_1X1, "image/png")},
        headers=admin_headers,
    )
    assert voucher.status_code == 201
    voucher_id = voucher.json()["id"]

    # 店员与超管全部被 403 拒绝
    for headers in (staff_headers, superadmin_headers):
        assert client.get("/api/v1/channel-finance", headers=headers).status_code == 403
        assert (
            client.put(
                "/api/v1/channel-finance/config",
                json={"opening_balance_cents": 100, "opening_note": ""},
                headers=headers,
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/channel-finance/entries",
                json={"kind": "expense", "amount_cents": 100, "reason": "x"},
                headers=headers,
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/v1/channel-finance/entries/{entry_id}",
                json={"reason": "y"},
                headers=headers,
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/channel-finance/entries/{entry_id}/void",
                json={"note": "x"},
                headers=headers,
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/channel-finance/entries/{entry_id}/vouchers",
                files={"file": ("p.png", PNG_1X1, "image/png")},
                headers=headers,
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/v1/channel-finance/vouchers/{voucher_id}", headers=headers
            ).status_code
            == 403
        )
        assert (
            client.delete(
                f"/api/v1/channel-finance/vouchers/{voucher_id}", headers=headers
            ).status_code
            == 403
        )


def test_opening_balance_manual_entries_edit_void_and_filters(client, admin_headers) -> None:
    # 期初结余支持负数与备注
    cfg = client.put(
        "/api/v1/channel-finance/config",
        json={"opening_balance_cents": 10000, "opening_note": "12月期初结存"},
        headers=admin_headers,
    )
    assert cfg.status_code == 200
    assert cfg.json()["opening_balance_cents"] == 10000
    assert cfg.json()["opening_note"] == "12月期初结存"

    # 昨日其他收入 +2000，今日支出 -3500，今日支出 -1500（随后作废）
    inc = client.post(
        "/api/v1/channel-finance/entries",
        json={
            "kind": "income",
            "amount_cents": 2000,
            "occurred_on": YESTERDAY,
            "reason": "比赛赞助",
            "handler_name": "赞助方A",
        },
        headers=admin_headers,
    )
    assert inc.status_code == 201

    exp1 = client.post(
        "/api/v1/channel-finance/entries",
        json={
            "kind": "expense",
            "amount_cents": 3500,
            "occurred_on": TODAY,
            "reason": "群内发红包",
            "handler_name": "小李",
        },
        headers=admin_headers,
    )
    assert exp1.status_code == 201
    exp1_id = exp1.json()["id"]

    exp2 = client.post(
        "/api/v1/channel-finance/entries",
        json={
            "kind": "expense",
            "amount_cents": 1500,
            "occurred_on": TODAY,
            "reason": "录错的一笔",
        },
        headers=admin_headers,
    )
    assert exp2.status_code == 201
    exp2_id = exp2.json()["id"]

    # 编辑 exp1（改原因与经手人，不改金额和类型）
    patched = client.patch(
        f"/api/v1/channel-finance/entries/{exp1_id}",
        json={"reason": "周赛冠军奖金", "handler_name": "店长本人"},
        headers=admin_headers,
    )
    assert patched.status_code == 200
    assert patched.json()["reason"] == "周赛冠军奖金"
    assert patched.json()["handler_name"] == "店长本人"
    assert patched.json()["amount_cents"] == 3500

    # 作废 exp2
    voided = client.post(
        f"/api/v1/channel-finance/entries/{exp2_id}/void",
        json={"note": "金额填错了"},
        headers=admin_headers,
    )
    assert voided.status_code == 200
    assert voided.json()["voided"] is True
    assert voided.json()["void_note"] == "金额填错了"
    assert voided.json()["editable"] is False
    assert voided.json()["voidable"] is False

    # 已作废不可再编辑或重复作废
    assert (
        client.patch(
            f"/api/v1/channel-finance/entries/{exp2_id}",
            json={"reason": "再改"},
            headers=admin_headers,
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/v1/channel-finance/entries/{exp2_id}/void",
            json={"note": "再作废"},
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 只看今日：区间收入=0, 区间支出=3500, 区间净结余=-3500，但全历史总余额仍=10000+2000-3500=8500
    today_res = client.get(
        "/api/v1/channel-finance",
        params={"date_from": TODAY, "date_to": TODAY},
        headers=admin_headers,
    )
    assert today_res.status_code == 200
    data = today_res.json()
    assert data["balance"]["current_balance_cents"] == 8500
    assert data["balance"]["all_income_cents"] == 2000
    assert data["balance"]["all_expense_cents"] == 3500
    assert data["period_summary"]["income_cents"] == 0
    assert data["period_summary"]["expense_cents"] == 3500
    assert data["period_summary"]["net_cents"] == -3500
    assert data["period_summary"]["live_count"] == 1
    assert data["period_summary"]["voided_count"] == 1
    assert len(data["items"]) == 2

    # 关键词与状态筛选
    kw_res = client.get(
        "/api/v1/channel-finance",
        params={"q": "赞助", "status": "live"},
        headers=admin_headers,
    ).json()
    assert kw_res["total"] == 1
    assert kw_res["items"][0]["reason"] == "比赛赞助"


def test_vouchers_upload_validation_limit_download_and_isolation(client, admin_headers) -> None:
    created = client.post(
        "/api/v1/channel-finance/entries",
        json={"kind": "expense", "amount_cents": 8800, "reason": "设备维修"},
        headers=admin_headers,
    ).json()
    entry_id = created["id"]

    # 非图片魔数应拒绝
    bad = client.post(
        f"/api/v1/channel-finance/entries/{entry_id}/vouchers",
        files={"file": ("fake.png", b"not-an-image-payload", "image/png")},
        headers=admin_headers,
    )
    assert bad.status_code == 400

    # 最多上传 5 张
    voucher_ids = []
    for idx in range(5):
        up = client.post(
            f"/api/v1/channel-finance/entries/{entry_id}/vouchers",
            files={"file": (f"p{idx}.png", PNG_1X1, "image/png")},
            headers=admin_headers,
        )
        assert up.status_code == 201
        voucher_ids.append(up.json()["id"])

    over = client.post(
        f"/api/v1/channel-finance/entries/{entry_id}/vouchers",
        files={"file": ("p6.png", PNG_1X1, "image/png")},
        headers=admin_headers,
    )
    assert over.status_code == 400
    assert "最多" in over.json()["detail"]

    # 下载鉴权读取原图
    dl = client.get(
        f"/api/v1/channel-finance/vouchers/{voucher_ids[0]}", headers=admin_headers
    )
    assert dl.status_code == 200
    assert dl.headers["content-type"].startswith("image/png")
    assert dl.content == PNG_1X1

    # 另一商家管理员读取/删除/编辑均返回 404
    m2_id = create_merchant_direct("二店")
    m2_admin = create_user_direct("m2boss", role="admin", display_name="二店店长", merchant_id=m2_id)
    assert (
        client.get(
            f"/api/v1/channel-finance/vouchers/{voucher_ids[0]}",
            headers=m2_admin["headers"],
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/v1/channel-finance/vouchers/{voucher_ids[0]}",
            headers=m2_admin["headers"],
        ).status_code
        == 404
    )

    # 本店删除一张后文件从 5 变 4，允许继续补传，已删除的下载返回 404
    assert (
        client.delete(
            f"/api/v1/channel-finance/vouchers/{voucher_ids[0]}",
            headers=admin_headers,
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/channel-finance/vouchers/{voucher_ids[0]}",
            headers=admin_headers,
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/channel-finance/entries/{entry_id}/vouchers",
            files={"file": ("p_new.jpg", b"\xff\xd8\xff\xe0jpgdata", "image/jpeg")},
            headers=admin_headers,
        ).status_code
        == 201
    )

    # 作废后禁止继续上传/删除凭证
    assert (
        client.post(
            f"/api/v1/channel-finance/entries/{entry_id}/void",
            json={"note": "撤掉"},
            headers=admin_headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/channel-finance/entries/{entry_id}/vouchers",
            files={"file": ("after.png", PNG_1X1, "image/png")},
            headers=admin_headers,
        ).status_code
        == 400
    )
    assert (
        client.delete(
            f"/api/v1/channel-finance/vouchers/{voucher_ids[1]}",
            headers=admin_headers,
        ).status_code
        == 400
    )


def test_salary_pay_and_void_sync_channel_income(
    client, admin_headers, admin, staff
) -> None:
    # 给 staff 设置 40% 自定义分红，admin 保持默认 50%
    assert (
        client.patch(
            f"/api/v1/users/{staff['id']}",
            json={"dividend_rate_percent": 40},
            headers=admin_headers,
        ).status_code
        == 200
    )

    p1 = new_player(client, admin_headers, "客人1")
    p2 = new_player(client, admin_headers, "客人2")
    w_staff = new_player(client, admin_headers, "店员工资卡")
    w_admin = new_player(client, admin_headers, "店长工资卡")

    assert (
        client.post(
            "/api/v1/salary/bind",
            json={"user_id": staff["id"], "player_id": w_staff["id"]},
            headers=admin_headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/salary/bind",
            json={"user_id": admin["id"], "player_id": w_admin["id"]},
            headers=admin_headers,
        ).status_code
        == 200
    )

    # staff 开一局 1000 分茶水（40% -> 分红 400 分）；admin 开一局 1000 分茶水（50% -> 分红 500 分）
    # 总茶水 2000 分，总分红 900 分 => 频道收入 1100 分
    create_session(client, staff["headers"], [p1["id"], p2["id"]], tea=500)
    create_session(client, admin_headers, [p1["id"], p2["id"]], tea=500)

    # 第一批先只给 staff 发工资 -> 频道按当日总区间去重记入 1100 分
    pay1 = client.post(
        "/api/v1/salary/pay",
        json={"date_from": TODAY, "date_to": TODAY, "user_ids": [staff["id"]]},
        headers=admin_headers,
    )
    assert pay1.status_code == 201
    assert pay1.json()["channel_income_cents"] == 1100
    b1 = pay1.json()["batch_id"]

    cf1 = client.get("/api/v1/channel-finance", headers=admin_headers).json()
    assert cf1["balance"]["current_balance_cents"] == 1100
    assert len(cf1["items"]) == 1
    salary_entry = cf1["items"][0]
    assert salary_entry["source"] == "salary"
    assert salary_entry["kind"] == "income"
    assert salary_entry["amount_cents"] == 1100
    # admin 默认具备发薪权限：发薪自动行不可编辑，但允许独立作废
    assert salary_entry["editable"] is False
    assert salary_entry["voidable"] is True
    assert salary_entry["restorable"] is False

    # 发薪自动行在频道收支页不可手动编辑或传凭证
    assert (
        client.patch(
            f"/api/v1/channel-finance/entries/{salary_entry['id']}",
            json={"reason": "手改"},
            headers=admin_headers,
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/v1/channel-finance/entries/{salary_entry['id']}/vouchers",
            files={"file": ("p.png", PNG_1X1, "image/png")},
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 第二批同一工资日补发给 admin -> 频道收入不重复新增，保持 1 条且金额为 1100
    pay2 = client.post(
        "/api/v1/salary/pay",
        json={"date_from": TODAY, "date_to": TODAY, "user_ids": [admin["id"]]},
        headers=admin_headers,
    )
    assert pay2.status_code == 201
    b2 = pay2.json()["batch_id"]

    cf2 = client.get("/api/v1/channel-finance", headers=admin_headers).json()
    assert len(cf2["items"]) == 1
    assert cf2["balance"]["current_balance_cents"] == 1100

    # 只撤销第一批（第二批还在）-> 频道收入保留有效
    assert (
        client.post(
            "/api/v1/salary/void",
            json={"batch_id": b1, "note": "先撤第一批"},
            headers=admin_headers,
        ).status_code
        == 201
    )
    cf3 = client.get("/api/v1/channel-finance", headers=admin_headers).json()
    assert cf3["items"][0]["voided"] is False
    assert cf3["balance"]["current_balance_cents"] == 1100

    # 再撤销最后一批 -> 当日无任何有效工资，频道收入自动同步作废
    assert (
        client.post(
            "/api/v1/salary/void",
            json={"batch_id": b2, "note": "全撤重发"},
            headers=admin_headers,
        ).status_code
        == 201
    )
    cf4 = client.get("/api/v1/channel-finance", headers=admin_headers).json()
    assert cf4["balance"]["current_balance_cents"] == 0
    assert cf4["items"][0]["voided"] is True
    assert cf4["items"][0]["restorable"] is False
    assert "全撤重发" in cf4["items"][0]["void_note"]
    # 因发薪全部撤销而自动作废的频道收入，禁止直接恢复
    assert (
        client.post(
            f"/api/v1/channel-finance/entries/{cf4['items'][0]['id']}/restore",
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 重新发工资 -> 新生成有效频道收入行（与作废留痕共存，共 2 条，余额恢复 1100）
    pay3 = client.post(
        "/api/v1/salary/pay",
        json={"date_from": TODAY, "date_to": TODAY, "user_ids": [staff["id"], admin["id"]]},
        headers=admin_headers,
    )
    assert pay3.status_code == 201
    cf5 = client.get("/api/v1/channel-finance", headers=admin_headers).json()
    assert cf5["balance"]["current_balance_cents"] == 1100
    assert cf5["period_summary"]["live_count"] == 1
    assert cf5["period_summary"]["voided_count"] == 1


def test_platform_purge_cleans_channel_finance(client, superadmin) -> None:
    m_id = create_merchant_direct("待清商家")
    boss = create_user_direct("purge_boss", role="admin", display_name="店长", merchant_id=m_id)
    client.put(
        "/api/v1/channel-finance/config",
        json={"opening_balance_cents": 5000, "opening_note": "初始"},
        headers=boss["headers"],
    )
    entry = client.post(
        "/api/v1/channel-finance/entries",
        json={"kind": "expense", "amount_cents": 1200, "reason": "物料费"},
        headers=boss["headers"],
    ).json()
    client.post(
        f"/api/v1/channel-finance/entries/{entry['id']}/vouchers",
        files={"file": ("v.png", PNG_1X1, "image/png")},
        headers=boss["headers"],
    )

    purge = client.post(
        f"/api/v1/platform/merchants/{m_id}/purge",
        json={"confirm_name": "待清商家", "note": "清理测试"},
        headers=superadmin["headers"],
    )
    assert purge.status_code == 200
    assert purge.json()["merchant_id"] == m_id

    # 清空后再度访问该商家频道收支，期初与明细都归零
    after = client.get("/api/v1/channel-finance", headers=boss["headers"]).json()
    assert after["balance"]["current_balance_cents"] == 0
    assert after["total"] == 0


def test_expense_presets_config_and_validation(client, admin_headers) -> None:
    # 未配置时默认返回 7连败 / 辅助三胜 / 五杀（默认金额为空），默认选中 7连败
    initial = client.get("/api/v1/channel-finance", headers=admin_headers).json()["config"]
    assert initial["expense_presets"] == [
        {"label": "7连败", "default_amount_cents": None},
        {"label": "辅助三胜", "default_amount_cents": None},
        {"label": "五杀", "default_amount_cents": None},
    ]
    assert initial["default_expense_preset"] == "7连败"

    # 先设置期初结余
    assert (
        client.put(
            "/api/v1/channel-finance/config",
            json={"opening_balance_cents": 3000, "opening_note": "初始现金"},
            headers=admin_headers,
        ).status_code
        == 200
    )

    # 仅更新预设与默认项：保留期初结余不变
    updated = client.put(
        "/api/v1/channel-finance/config",
        json={
            "expense_presets": [
                {"label": "7连败", "default_amount_cents": 3000},
                {"label": "辅助三胜", "default_amount_cents": 2000},
                {"label": "五杀", "default_amount_cents": 5000},
                {"label": "超神", "default_amount_cents": None},
            ],
            "default_expense_preset": "五杀",
        },
        headers=admin_headers,
    )
    assert updated.status_code == 200
    cfg = updated.json()
    assert cfg["opening_balance_cents"] == 3000
    assert cfg["opening_note"] == "初始现金"
    assert cfg["default_expense_preset"] == "五杀"
    assert cfg["expense_presets"][0] == {"label": "7连败", "default_amount_cents": 3000}

    # 仅改期初结余：保留预设不变
    updated2 = client.put(
        "/api/v1/channel-finance/config",
        json={"opening_balance_cents": -500},
        headers=admin_headers,
    ).json()
    assert updated2["opening_balance_cents"] == -500
    assert updated2["default_expense_preset"] == "五杀"
    assert len(updated2["expense_presets"]) == 4

    # 支持把默认项设为「其他」
    updated3 = client.put(
        "/api/v1/channel-finance/config",
        json={"default_expense_preset": "其他"},
        headers=admin_headers,
    ).json()
    assert updated3["default_expense_preset"] == "其他"

    # 非法预设校验：禁止添加「其他」、禁止重复名称
    assert (
        client.put(
            "/api/v1/channel-finance/config",
            json={"expense_presets": [{"label": "其他", "default_amount_cents": 100}]},
            headers=admin_headers,
        ).status_code
        == 400
    )
    assert (
        client.put(
            "/api/v1/channel-finance/config",
            json={
                "expense_presets": [
                    {"label": "五杀", "default_amount_cents": 100},
                    {"label": "五杀", "default_amount_cents": 200},
                ]
            },
            headers=admin_headers,
        ).status_code
        == 400
    )


def test_salary_channel_income_manual_void_and_restore(
    client, admin_headers, admin, staff
) -> None:
    # 普通门店管理员（未开启发工资权限）不能作废或恢复发薪自动收入
    plain_admin = create_user_direct(
        "plain_admin_cf",
        role="admin",
        display_name="普通店长",
        can_pay_salary=False,
    )
    p1 = new_player(client, admin_headers, "发薪测试客1")
    p2 = new_player(client, admin_headers, "发薪测试客2")
    w_staff = new_player(client, admin_headers, "店员薪资户")
    w_admin = new_player(client, admin_headers, "店长薪资户")

    assert (
        client.post(
            "/api/v1/salary/bind",
            json={"user_id": staff["id"], "player_id": w_staff["id"]},
            headers=admin_headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/salary/bind",
            json={"user_id": admin["id"], "player_id": w_admin["id"]},
            headers=admin_headers,
        ).status_code
        == 200
    )

    # staff 开一局 1000 分茶水（50% -> 分红 500 分），admin 开一局 1000 分茶水（50% -> 分红 500 分）
    # 总茶水 2000，总分红 1000 => 频道收入 1000 分
    create_session(client, staff["headers"], [p1["id"], p2["id"]], tea=500)
    create_session(client, admin_headers, [p1["id"], p2["id"]], tea=500)

    pay1 = client.post(
        "/api/v1/salary/pay",
        json={"date_from": TODAY, "date_to": TODAY, "user_ids": [staff["id"]]},
        headers=admin_headers,
    )
    assert pay1.status_code == 201
    b1 = pay1.json()["batch_id"]

    # 未开发薪权限的管理员看到 voidable=False，调作废返回 403
    cf_plain = client.get("/api/v1/channel-finance", headers=plain_admin["headers"]).json()
    entry_id = cf_plain["items"][0]["id"]
    assert cf_plain["items"][0]["voidable"] is False
    assert (
        client.post(
            f"/api/v1/channel-finance/entries/{entry_id}/void",
            json={"note": "越权作废"},
            headers=plain_admin["headers"],
        ).status_code
        == 403
    )

    # 有发薪权限的管理员可独立作废发薪自动收入，且不动员工押金和发薪记录
    voided = client.post(
        f"/api/v1/channel-finance/entries/{entry_id}/void",
        json={"note": "当日收入已计入期初"},
        headers=admin_headers,
    )
    assert voided.status_code == 200
    v_data = voided.json()
    assert v_data["voided"] is True
    assert v_data["void_note"] == "当日收入已计入期初"
    assert v_data["voidable"] is False
    assert v_data["restorable"] is True

    # 频道余额归零，但员工工资账户余额仍为 500，发薪记录仍有效
    cf_after_void = client.get("/api/v1/channel-finance", headers=admin_headers).json()
    assert cf_after_void["balance"]["current_balance_cents"] == 0
    staff_wallet = client.get(
        f"/api/v1/players/{w_staff['id']}", headers=admin_headers
    ).json()
    assert staff_wallet["deposit_cents"] == 500
    records = client.get("/api/v1/salary/records", headers=admin_headers).json()
    assert records["items"][0]["status"] == "live"

    # 无发薪权限管理员看不到恢复按钮，调恢复返回 403
    cf_plain_voided = client.get(
        "/api/v1/channel-finance", headers=plain_admin["headers"]
    ).json()
    assert cf_plain_voided["items"][0]["restorable"] is False
    assert (
        client.post(
            f"/api/v1/channel-finance/entries/{entry_id}/restore",
            headers=plain_admin["headers"],
        ).status_code
        == 403
    )

    # 有发薪权限管理员恢复后，重新计入频道余额
    restored = client.post(
        f"/api/v1/channel-finance/entries/{entry_id}/restore",
        headers=admin_headers,
    )
    assert restored.status_code == 200
    r_data = restored.json()
    assert r_data["voided"] is False
    assert r_data["void_note"] == ""
    assert r_data["voidable"] is True
    assert r_data["restorable"] is False
    assert (
        client.get("/api/v1/channel-finance", headers=admin_headers).json()["balance"][
            "current_balance_cents"
        ]
        == 1000
    )

    # 手动记录作废后不可恢复
    manual = client.post(
        "/api/v1/channel-finance/entries",
        json={"kind": "expense", "amount_cents": 200, "reason": "五杀"},
        headers=admin_headers,
    ).json()
    assert (
        client.post(
            f"/api/v1/channel-finance/entries/{manual['id']}/void",
            json={"note": "手误"},
            headers=admin_headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/channel-finance/entries/{manual['id']}/restore",
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 再次手动作废该发薪自动收入，随后同工资日补发另一人 -> 新建一条有效发薪自动收入，旧行不可恢复（防重复）
    assert (
        client.post(
            f"/api/v1/channel-finance/entries/{entry_id}/void",
            json={"note": "先作废"},
            headers=admin_headers,
        ).status_code
        == 200
    )
    pay2 = client.post(
        "/api/v1/salary/pay",
        json={"date_from": TODAY, "date_to": TODAY, "user_ids": [admin["id"]]},
        headers=admin_headers,
    )
    assert pay2.status_code == 201
    b2 = pay2.json()["batch_id"]

    cf_after_repay = client.get(
        "/api/v1/channel-finance", params={"kind": "income"}, headers=admin_headers
    ).json()
    assert cf_after_repay["balance"]["current_balance_cents"] == 1000 - 0
    assert len(cf_after_repay["items"]) == 2
    old_row = next(item for item in cf_after_repay["items"] if item["id"] == entry_id)
    assert old_row["voided"] is True
    assert old_row["restorable"] is False
    assert (
        client.post(
            f"/api/v1/channel-finance/entries/{entry_id}/restore",
            headers=admin_headers,
        ).status_code
        == 400
    )

    # 全部撤销当天两批工资 -> 新行同步作废，旧行与新行均不可恢复
    assert (
        client.post(
            "/api/v1/salary/void",
            json={"batch_id": b1, "note": "撤1"},
            headers=admin_headers,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/salary/void",
            json={"batch_id": b2, "note": "撤2"},
            headers=admin_headers,
        ).status_code
        == 201
    )
    for item in client.get(
        "/api/v1/channel-finance", params={"kind": "income"}, headers=admin_headers
    ).json()["items"]:
        assert item["voided"] is True
        assert item["restorable"] is False
        assert (
            client.post(
                f"/api/v1/channel-finance/entries/{item['id']}/restore",
                headers=admin_headers,
            ).status_code
            == 400
        )


def test_channel_finance_running_balance_and_void_backfill(
    client, admin_headers
) -> None:
    # 设置期初结余 100 元
    assert (
        client.put(
            "/api/v1/channel-finance/config",
            json={"opening_balance_cents": 10000},
            headers=admin_headers,
        ).status_code
        == 200
    )
    e1 = client.post(
        "/api/v1/channel-finance/entries",
        json={
            "kind": "income",
            "amount_cents": 5000,
            "occurred_on": "2026-12-01",
            "reason": "收入1",
        },
        headers=admin_headers,
    ).json()
    e2 = client.post(
        "/api/v1/channel-finance/entries",
        json={
            "kind": "expense",
            "amount_cents": 3000,
            "occurred_on": "2026-12-03",
            "reason": "支出2",
        },
        headers=admin_headers,
    ).json()
    ev = client.post(
        "/api/v1/channel-finance/entries",
        json={
            "kind": "expense",
            "amount_cents": 9900,
            "occurred_on": "2026-12-02",
            "reason": "将作废",
        },
        headers=admin_headers,
    ).json()
    assert (
        client.post(
            f"/api/v1/channel-finance/entries/{ev['id']}/void",
            json={"note": "录入错误"},
            headers=admin_headers,
        ).status_code
        == 200
    )
    # 补录 2026-12-02 支出 20 元 → 自动插在 e1 和 e2 之间
    eb = client.post(
        "/api/v1/channel-finance/entries",
        json={
            "kind": "expense",
            "amount_cents": 2000,
            "occurred_on": "2026-12-02",
            "reason": "补录支出",
        },
        headers=admin_headers,
    ).json()

    all_res = client.get("/api/v1/channel-finance", headers=admin_headers).json()
    assert all_res["balance"]["current_balance_cents"] == 10000
    by_id = {row["id"]: row for row in all_res["items"]}
    assert (by_id[e1["id"]]["balance_before_cents"], by_id[e1["id"]]["balance_after_cents"]) == (10000, 15000)
    assert (by_id[eb["id"]]["balance_before_cents"], by_id[eb["id"]]["balance_after_cents"]) == (15000, 13000)
    assert (by_id[e2["id"]]["balance_before_cents"], by_id[e2["id"]]["balance_after_cents"]) == (13000, 10000)
    assert by_id[ev["id"]]["balance_before_cents"] is None
    assert by_id[ev["id"]]["balance_after_cents"] is None

    # 筛选单类型（仅支出）与分页时仍按全量有效流水回放真实余额
    exp_res = client.get(
        "/api/v1/channel-finance",
        params={"kind": "expense", "status": "live", "page": 1, "page_size": 1},
        headers=admin_headers,
    ).json()
    assert exp_res["items"][0]["id"] == e2["id"]
    assert exp_res["items"][0]["balance_before_cents"] == 13000
    assert exp_res["items"][0]["balance_after_cents"] == 10000

    # 修改期初结余后各行同步重算
    assert (
        client.put(
            "/api/v1/channel-finance/config",
            json={"opening_balance_cents": 20000},
            headers=admin_headers,
        ).status_code
        == 200
    )
    res2 = client.get("/api/v1/channel-finance", headers=admin_headers).json()
    assert res2["items"][0]["balance_after_cents"] == 20000

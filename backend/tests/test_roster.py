"""小工具「报名名单」接口测试。"""

from __future__ import annotations

BASE = "/api/v1/tools/roster"


def test_default_roster_and_title_update(client, admin_headers, staff_headers) -> None:
    res = client.get(BASE, headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["title"] == "报名名单"
    assert data["extra_columns"] == []
    assert data["entries"] == []

    # 店员也可以修改标题
    upd = client.patch(
        f"{BASE}/title", json={"title": "极光杯 S3 报名名单"}, headers=staff_headers
    )
    assert upd.status_code == 200
    assert upd.json()["title"] == "极光杯 S3 报名名单"


def test_custom_columns_crud_and_cascade_cleanup(client, admin_headers) -> None:
    # 新增「积分」列
    added = client.post(f"{BASE}/columns", json={"label": "积分"}, headers=admin_headers)
    assert added.status_code == 201, added.text
    cols = added.json()["extra_columns"]
    assert len(cols) == 1
    col_key = cols[0]["key"]
    assert cols[0]["label"] == "积分"

    # 重复列名或保留列名报错
    dup = client.post(f"{BASE}/columns", json={"label": "积分"}, headers=admin_headers)
    assert dup.status_code == 400
    reserved = client.post(f"{BASE}/columns", json={"label": "段位"}, headers=admin_headers)
    assert reserved.status_code == 400

    # 新建一行并填积分
    entry = client.post(
        f"{BASE}/entries",
        json={"game_id": "yuumi", "rank_text": "千分", "role_text": "AD", "extra_values": {col_key: "120"}},
        headers=admin_headers,
    )
    assert entry.status_code == 201
    assert entry.json()["extra_values"][col_key] == "120"

    # 重命名列，原数据保留
    renamed = client.patch(
        f"{BASE}/columns/{col_key}", json={"label": "总积分"}, headers=admin_headers
    )
    assert renamed.status_code == 200
    assert renamed.json()["extra_columns"][0]["label"] == "总积分"
    assert renamed.json()["entries"][0]["extra_values"][col_key] == "120"

    # 删除列，数据同步清理
    deleted = client.delete(f"{BASE}/columns/{col_key}", headers=admin_headers)
    assert deleted.status_code == 200
    assert deleted.json()["extra_columns"] == []
    assert deleted.json()["entries"][0]["extra_values"] == {}


def test_entries_crud_and_sorting(client, admin_headers, staff_headers) -> None:
    col_res = client.post(f"{BASE}/columns", json={"label": "积分"}, headers=admin_headers)
    score_key = col_res.json()["extra_columns"][0]["key"]

    samples = [
        {"game_id": "空段位", "rank_text": "", "role_text": "中单", "extra_values": {score_key: ""}},
        {"game_id": "黄金哥", "rank_text": "黄金1", "role_text": "上单", "extra_values": {score_key: "20"}},
        {"game_id": "王者哥", "rank_text": "千分", "role_text": "AD", "extra_values": {score_key: "100"}},
        {"game_id": "钻石哥", "rank_text": "钻2", "role_text": "打野", "extra_values": {score_key: "5"}},
        {"game_id": "大师哥", "rank_text": "大师200分", "role_text": "打野", "extra_values": {score_key: "待定"}},
    ]
    created_ids = []
    for item in samples:
        r = client.post(f"{BASE}/entries", json=item, headers=staff_headers)
        assert r.status_code == 201
        created_ids.append(r.json()["id"])

    # 按段位排序并落库
    sorted_rank = client.post(f"{BASE}/sort", json={"by": "rank"}, headers=staff_headers)
    assert sorted_rank.status_code == 200
    assert [e["game_id"] for e in sorted_rank.json()["entries"]] == [
        "王者哥",
        "大师哥",
        "钻石哥",
        "黄金哥",
        "空段位",
    ]

    # 按自定义「积分」列排序：数字按数值大小降序（100 > 20 > 5），再非数字文本，再空值
    sorted_score = client.post(f"{BASE}/sort", json={"by": score_key}, headers=admin_headers)
    assert sorted_score.status_code == 200
    assert [e["game_id"] for e in sorted_score.json()["entries"]] == [
        "王者哥",
        "黄金哥",
        "钻石哥",
        "大师哥",
        "空段位",
    ]

    # 重新 GET 验证顺序已落库同步
    fetched = client.get(BASE, headers=staff_headers).json()
    assert [e["game_id"] for e in fetched["entries"]] == [
        "王者哥",
        "黄金哥",
        "钻石哥",
        "大师哥",
        "空段位",
    ]

    # 行内更新与删除
    upd = client.patch(
        f"{BASE}/entries/{created_ids[0]}",
        json={"rank_text": "翡翠1", "extra_values": {score_key: "88"}},
        headers=staff_headers,
    )
    assert upd.status_code == 200
    assert upd.json()["rank_text"] == "翡翠1"
    assert upd.json()["extra_values"][score_key] == "88"

    rem = client.delete(f"{BASE}/entries/{created_ids[0]}", headers=admin_headers)
    assert rem.status_code == 200
    assert len(client.get(BASE, headers=admin_headers).json()["entries"]) == 4


def test_roster_tenant_isolation(client, admin_headers, admin_b_headers) -> None:
    created = client.post(
        f"{BASE}/entries",
        json={"game_id": "本店选手", "rank_text": "大师", "role_text": "AD"},
        headers=admin_headers,
    )
    assert created.status_code == 201
    entry_id = created.json()["id"]

    # 另一商家看不到本店记录
    other_data = client.get(BASE, headers=admin_b_headers).json()
    assert other_data["entries"] == []

    # 另一商家不能修改或删除本店记录
    assert (
        client.patch(
            f"{BASE}/entries/{entry_id}",
            json={"game_id": "篡改"},
            headers=admin_b_headers,
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"{BASE}/entries/{entry_id}", headers=admin_b_headers
        ).status_code
        == 404
    )


def test_clear_entries_preserves_title_and_columns(
    client, admin_headers, staff_headers, admin_b_headers
) -> None:
    # 商家 A 修改标题、加自定义列、添 2 条记录
    assert (
        client.patch(
            f"{BASE}/title", json={"title": "极光宝宝杯 S1"}, headers=admin_headers
        ).status_code
        == 200
    )
    col_res = client.post(f"{BASE}/columns", json={"label": "队伍"}, headers=admin_headers)
    assert col_res.status_code == 201
    col_key = col_res.json()["extra_columns"][0]["key"]

    for name in ("选手甲", "选手乙"):
        assert (
            client.post(
                f"{BASE}/entries",
                json={"game_id": name, "rank_text": "翡翠1", "extra_values": {col_key: "1队"}},
                headers=admin_headers,
            ).status_code
            == 201
        )

    # 商家 B 也有一条数据，验证清空互不影响
    assert (
        client.post(
            f"{BASE}/entries",
            json={"game_id": "外店选手"},
            headers=admin_b_headers,
        ).status_code
        == 201
    )

    # 店员也可以清空商家 A 名单
    cleared = client.delete(f"{BASE}/entries", headers=staff_headers)
    assert cleared.status_code == 200
    data = cleared.json()
    assert data["cleared_count"] == 2
    assert data["entries"] == []
    assert data["title"] == "极光宝宝杯 S1"
    assert len(data["extra_columns"]) == 1
    assert data["extra_columns"][0]["label"] == "队伍"

    # 空表重复清空依然幂等返回 0
    again = client.delete(f"{BASE}/entries", headers=admin_headers)
    assert again.status_code == 200
    assert again.json()["cleared_count"] == 0

    # 商家 B 数据不受影响
    assert len(client.get(BASE, headers=admin_b_headers).json()["entries"]) == 1


def test_public_roster_endpoint(client, admin, admin_headers, monkeypatch) -> None:
    from app.config import settings

    # 修改标题、加自定义列并添一条记录，配置公开名单指向测试商家
    assert (
        client.patch(
            f"{BASE}/title", json={"title": "宝宝杯参赛名单"}, headers=admin_headers
        ).status_code
        == 200
    )
    col_res = client.post(f"{BASE}/columns", json={"label": "是否缴费"}, headers=admin_headers)
    col_key = col_res.json()["extra_columns"][0]["key"]
    assert (
        client.post(
            f"{BASE}/entries",
            json={
                "game_id": "公开选手",
                "rank_text": "翡翠2",
                "role_text": "打野",
                "extra_values": {col_key: "已交"},
            },
            headers=admin_headers,
        ).status_code
        == 201
    )

    monkeypatch.setattr(
        settings, "public_roster_merchant_name", admin["merchant_name"]
    )
    # 无需登录头即可访问
    pub = client.get("/api/v1/public/roster")
    assert pub.status_code == 200
    payload = pub.json()
    assert payload["merchant_name"] == admin["merchant_name"]
    assert payload["title"] == "宝宝杯参赛名单"
    assert payload["extra_columns"][0]["label"] == "是否缴费"
    assert len(payload["entries"]) == 1
    assert payload["entries"][0]["game_id"] == "公开选手"
    assert payload["entries"][0]["extra_values"][col_key] == "已交"

    # 找不到目标商家返回 404
    monkeypatch.setattr(settings, "public_roster_merchant_name", "不存在的商家XYZ")
    missing = client.get("/api/v1/public/roster")
    assert missing.status_code == 404


def test_roster_poster_upload_preview_public_and_delete(
    client, admin, admin_headers, staff_headers, admin_b_headers, monkeypatch
) -> None:
    from app.config import settings

    monkeypatch.setattr(
        settings, "public_roster_merchant_name", admin["merchant_name"]
    )

    # 初始无自定义海报
    init = client.get(BASE, headers=admin_headers).json()
    assert init["has_poster"] is False
    assert client.get(f"{BASE}/poster", headers=admin_headers).status_code == 404
    assert client.get("/api/v1/public/roster/poster").status_code == 404

    # 非图片魔数被拒
    bad = client.post(
        f"{BASE}/poster",
        files={"file": ("evil.png", b"not-a-real-image", "image/png")},
        headers=staff_headers,
    )
    assert bad.status_code == 400

    # 店员可上传合法 PNG
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    up = client.post(
        f"{BASE}/poster",
        files={"file": ("cup-poster.png", png_bytes, "image/png")},
        headers=staff_headers,
    )
    assert up.status_code == 201, up.text
    up_data = up.json()
    assert up_data["has_poster"] is True
    assert up_data["poster_version"]

    # 本店私有预览返回一致内容，另一商家 404（多商家隔离）
    priv = client.get(f"{BASE}/poster", headers=admin_headers)
    assert priv.status_code == 200
    assert priv.content == png_bytes
    assert client.get(f"{BASE}/poster", headers=admin_b_headers).status_code == 404

    # 公开名单同步返回自定义海报地址，并可直接访问该图片
    pub = client.get("/api/v1/public/roster").json()
    assert pub["has_custom_poster"] is True
    assert pub["poster_url"] and pub["poster_url"].startswith("/api/v1/public/roster/poster?v=")
    pub_img = client.get(pub["poster_url"])
    assert pub_img.status_code == 200
    assert pub_img.content == png_bytes

    # 用 JPG 替换原 PNG，应清理旧文件并更新 MIME
    jpg_bytes = b"\xff\xd8\xff\xe0" + b"\x11" * 40
    replaced = client.post(
        f"{BASE}/poster",
        files={"file": ("next-cup.jpg", jpg_bytes, "image/jpeg")},
        headers=admin_headers,
    )
    assert replaced.status_code == 201
    pub_jpg = client.get("/api/v1/public/roster/poster")
    assert pub_jpg.status_code == 200
    assert pub_jpg.headers["content-type"].startswith("image/jpeg")
    assert pub_jpg.content == jpg_bytes

    # 删除自定义海报后恢复默认，公开接口 poster_url=None
    deleted = client.delete(f"{BASE}/poster", headers=staff_headers)
    assert deleted.status_code == 200
    assert deleted.json()["has_poster"] is False
    pub_after = client.get("/api/v1/public/roster").json()
    assert pub_after["has_custom_poster"] is False
    assert pub_after["poster_url"] is None
    assert client.get("/api/v1/public/roster/poster").status_code == 404


def test_roster_tracks_operator_and_hides_in_public(
    client, admin, admin_headers, staff, staff_headers, monkeypatch
) -> None:
    """报名名单记录添加人与最后编辑人，保留原添加人；禁止同名自定义列；公开接口不泄露内部店员。"""
    from app.config import settings

    monkeypatch.setattr(
        settings, "public_roster_merchant_name", admin["merchant_name"]
    )

    # 禁止新增与内置列同名的「操作人」自定义列
    bad_col = client.post(
        f"{BASE}/columns",
        json={"label": "操作人"},
        headers=admin_headers,
    )
    assert bad_col.status_code == 400

    # 店员新增一条记录，operator / updated_by 均为该店员
    created = client.post(
        f"{BASE}/entries",
        json={"game_id": "追踪选手#100", "rank_text": "钻1", "role_text": "AD"},
        headers=staff_headers,
    )
    assert created.status_code == 201, created.text
    entry = created.json()
    assert entry["operator"]["id"] == staff["id"]
    assert entry["updated_by"]["id"] == staff["id"]

    # 管理员编辑该行后，operator 仍保留原添加人（店员），updated_by 更新为管理员
    updated = client.patch(
        f"{BASE}/entries/{entry['id']}",
        json={"rank_text": "大师100分"},
        headers=admin_headers,
    )
    assert updated.status_code == 200, updated.text
    u_data = updated.json()
    assert u_data["operator"]["id"] == staff["id"]
    assert u_data["updated_by"]["id"] == admin["id"]

    # 列表接口返回完整 operator / updated_by
    listed = client.get(BASE, headers=admin_headers).json()["entries"]
    found = next(r for r in listed if r["id"] == entry["id"])
    assert found["operator"]["id"] == staff["id"]
    assert found["updated_by"]["id"] == admin["id"]

    # 对外公开赛事页名单接口绝不暴露内部 operator / updated_by
    pub = client.get("/api/v1/public/roster").json()["entries"]
    pub_row = next(r for r in pub if r["id"] == entry["id"])
    assert "operator" not in pub_row
    assert "updated_by" not in pub_row

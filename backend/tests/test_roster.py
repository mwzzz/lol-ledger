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

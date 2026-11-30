"""名称管理接口：新增、改名（含账号联动）、删除（被引用时拒绝）。"""

import pytest

from myUtils import user_name_api


def _add(client, name):
    return client.post("/addUserName", json={"userName": name})


def _insert_account(sql, name, platform_type=3):
    sql("INSERT INTO user_info (type, filePath, userName) VALUES (?, ?, ?)",
        (platform_type, "cookie.json", name))


def test_list_returns_names_in_id_order(client, sql):
    _add(client, "甲")
    _add(client, "乙")

    body = client.get("/getUserNames").get_json()

    assert body["code"] == 200
    assert [item["userName"] for item in body["data"]] == ["甲", "乙"]


def test_add_rejects_blank_and_duplicate(client):
    blank = client.post("/addUserName", json={"userName": "   "})
    assert blank.status_code == 400
    assert blank.get_json()["msg"] == "名称不能为空"

    assert _add(client, "小号").status_code == 200
    duplicate = _add(client, "小号")
    assert duplicate.status_code == 409
    assert duplicate.get_json()["msg"] == "名称已存在"


def test_add_reports_database_failure(client, monkeypatch):
    def boom():
        raise RuntimeError("库挂了")

    monkeypatch.setattr(user_name_api, "_connect", boom)
    response = _add(client, "小号")

    assert response.status_code == 500
    assert "添加名称失败" in response.get_json()["msg"]


def test_rename_updates_accounts_referencing_old_name(client, sql):
    _add(client, "旧名")
    _insert_account(sql, "旧名")

    response = client.post("/updateUserName", json={"id": 1, "userName": "新名"})

    assert response.status_code == 200
    assert response.get_json()["data"] == {"id": 1, "userName": "新名"}
    assert sql("SELECT userName FROM user_info")[0]["userName"] == "新名"


@pytest.mark.parametrize(
    ("payload", "status"),
    [
        ({"id": "1", "userName": "x"}, 400),
        ({"id": 1, "userName": "  "}, 400),
        ({"id": 99, "userName": "x"}, 404),
    ],
)
def test_rename_rejects_bad_input(client, payload, status):
    assert client.post("/updateUserName", json=payload).status_code == status


def test_rename_conflict_rolls_back_both_tables(client, sql):
    _add(client, "甲")
    _add(client, "乙")
    _insert_account(sql, "乙")

    response = client.post("/updateUserName", json={"id": 2, "userName": "甲"})

    assert response.status_code == 409
    assert sql("SELECT userName FROM user_name ORDER BY id")[1]["userName"] == "乙"
    assert sql("SELECT userName FROM user_info")[0]["userName"] == "乙"


def test_delete_removes_unused_name_only(client):
    _add(client, "闲置")

    response = client.get("/deleteUserName?id=1")

    assert response.status_code == 200
    assert client.get("/getUserNames").get_json()["data"] == []


def test_delete_refuses_name_still_used_by_account(client, sql):
    _add(client, "在用")
    _insert_account(sql, "在用")

    response = client.get("/deleteUserName?id=1")

    assert response.status_code == 409
    assert "仍被 1 个账号使用" in response.get_json()["msg"]
    assert len(client.get("/getUserNames").get_json()["data"]) == 1


@pytest.mark.parametrize("query", ["", "?id=abc", "?id=99"])
def test_delete_rejects_bad_id(client, query):
    assert client.get(f"/deleteUserName{query}").status_code in (400, 404)

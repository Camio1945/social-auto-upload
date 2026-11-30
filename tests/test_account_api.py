"""账号接口：列表、Cookie 校验回写、删除、改名与打开平台发布页。"""

import asyncio
from pathlib import Path

import pytest

from myUtils import account_api, auth


@pytest.fixture(autouse=True)
def clean_open_accounts():
    """打开中的账号集合是模块级状态，用例之间必须清干净。"""
    account_api._open_accounts.clear()
    yield
    account_api._open_accounts.clear()


def _insert_account(sql, platform_type=3, name="小号", cookie="douyin.json"):
    sql(
        "INSERT INTO user_name (userName) VALUES (?)",
        (name,),
    )
    sql(
        "INSERT INTO user_info (type, filePath, userName) VALUES (?, ?, ?)",
        (platform_type, cookie, name),
    )


def _cookie_file(tmp_path, monkeypatch, name="douyin.json"):
    """把 BASE_DIR 指到临时目录，并按需造出 Cookie 文件。"""
    monkeypatch.setattr(account_api, "BASE_DIR", tmp_path)
    (tmp_path / "cookiesFile").mkdir()
    path = tmp_path / "cookiesFile" / name
    path.write_text("{}", encoding="utf-8")
    return path


def test_get_accounts_hides_retired_platform(client, sql):
    _insert_account(sql, 3, "抖音号")
    _insert_account(sql, 1, "小红书号")

    body = client.get("/getAccounts").get_json()

    assert body["code"] == 200
    assert [row[3] for row in body["data"]] == ["抖音号"]


def test_get_accounts_reports_failure(client, monkeypatch):
    monkeypatch.setattr(account_api, "_fetch_account_rows", lambda: 1 / 0)

    response = client.get("/getAccounts")

    assert response.status_code == 500
    assert "获取账号列表失败" in response.get_json()["msg"]


def test_valid_accounts_writes_status_back(client, sql, monkeypatch):
    _insert_account(sql, 3, "有效号")
    _insert_account(sql, 4, "失效号")

    async def fake_check(platform_type, _file_path):
        return platform_type == 3

    monkeypatch.setattr(account_api, "check_cookie", fake_check)

    body = client.get("/getValidAccounts").get_json()

    assert body["code"] == 200
    assert [row[4] for row in body["data"]] == [1, 0]
    stored = sql("SELECT status, lastCheckedAt FROM user_info ORDER BY id")
    assert [row["status"] for row in stored] == [1, 0]
    assert all(row["lastCheckedAt"] for row in stored)


def test_valid_accounts_keeps_status_when_check_raises(client, sql, monkeypatch):
    _insert_account(sql, 3, "出错号")
    sql("UPDATE user_info SET status = 1")

    async def boom(_platform_type, _file_path):
        raise RuntimeError("浏览器起不来")

    monkeypatch.setattr(account_api, "check_cookie", boom)

    body = client.get("/getValidAccounts").get_json()

    assert body["data"][0][4] == 1
    assert sql("SELECT status FROM user_info")[0]["status"] == 1


def test_delete_account_removes_row_and_cookie(client, sql, tmp_path, monkeypatch):
    cookie_path = _cookie_file(tmp_path, monkeypatch)
    _insert_account(sql, 3, "待删号")

    response = client.get("/deleteAccount?id=1")

    assert response.status_code == 200
    assert sql("SELECT id FROM user_info") == []
    assert not cookie_path.exists()


@pytest.mark.parametrize(("query", "status"), [("", 400), ("?id=abc", 400), ("?id=9", 404)])
def test_delete_account_rejects_bad_input(client, query, status):
    assert client.get(f"/deleteAccount{query}").status_code == status


def test_update_userinfo_rejects_missing_fields(client):
    assert client.post("/updateUserinfo", json={"id": 1}).status_code == 400


def test_update_userinfo_rejects_duplicate_name(client, sql):
    _insert_account(sql, 3, "甲")
    _insert_account(sql, 3, "乙")

    response = client.post("/updateUserinfo", json={"id": 2, "type": 3, "userName": "甲"})

    assert response.status_code == 409
    assert "该名称已在此平台添加过账号" in response.get_json()["msg"]


def test_update_userinfo_reports_missing_account(client):
    response = client.post("/updateUserinfo", json={"id": 9, "type": 3, "userName": "任意"})

    assert response.status_code == 404


def test_update_userinfo_saves_new_name(client, sql):
    _insert_account(sql, 3, "旧名")

    response = client.post("/updateUserinfo", json={"id": 1, "type": 3, "userName": "新名"})

    assert response.status_code == 200
    assert sql("SELECT userName FROM user_info")[0]["userName"] == "新名"


def test_update_userinfo_maps_constraint_and_unknown_errors(client, monkeypatch):
    import sqlite3

    def unique(*_args):
        raise sqlite3.IntegrityError("UNIQUE failed")

    monkeypatch.setattr(account_api, "update_user_info_record", unique)
    conflict = client.post("/updateUserinfo", json={"id": 1, "type": 3, "userName": "任意"})
    assert conflict.status_code == 409

    monkeypatch.setattr(account_api, "update_user_info_record", lambda *_: 1 / 0)
    broken = client.post("/updateUserinfo", json={"id": 1, "type": 3, "userName": "任意"})
    assert broken.status_code == 500


def test_open_account_validation(client, sql):
    assert client.post("/openAccount", json={"id": "x"}).status_code == 400
    assert client.post("/openAccount", json={"id": 9}).status_code == 404

    _insert_account(sql, 1, "小红书号")
    assert client.post("/openAccount", json={"id": 1}).status_code == 400


def test_open_account_requires_cookie(client, sql, tmp_path, monkeypatch):
    monkeypatch.setattr(account_api, "BASE_DIR", tmp_path)
    _insert_account(sql, 3, "抖音号")

    response = client.post("/openAccount", json={"id": 1})

    assert response.status_code == 404
    assert "Cookie 文件不存在" in response.get_json()["msg"]


def test_open_account_allows_one_browser_per_account(client, sql, tmp_path, monkeypatch):
    _cookie_file(tmp_path, monkeypatch)
    _insert_account(sql, 3, "抖音号")
    monkeypatch.setattr(account_api, "_open_worker", lambda *_: None)

    first = client.post("/openAccount", json={"id": 1})
    second = client.post("/openAccount", json={"id": 1})

    assert first.status_code == 200
    assert second.status_code == 409


def test_mark_account_valid_ignores_missing_arguments(client, sql):
    account_api.mark_account_valid("", 3)
    account_api.mark_account_valid("小号", None)
    assert sql("SELECT status FROM user_info") == []


def test_mark_account_valid_swallows_database_errors(monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("库挂了")

    monkeypatch.setattr(account_api, "ensure_last_checked_column", boom)
    account_api.mark_account_valid("小号", 3)


def test_ensure_last_checked_column_is_idempotent(client, sql):
    account_api.ensure_last_checked_column()
    account_api.ensure_last_checked_column()
    columns = [row["name"] for row in sql("PRAGMA table_info(user_info)")]
    assert "lastCheckedAt" in columns


def test_remove_cookie_file_handles_missing_and_broken_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(account_api, "BASE_DIR", tmp_path)
    account_api.remove_cookie_file({})
    account_api.remove_cookie_file({"filePath": "not-there.json"})

    (tmp_path / "cookiesFile").mkdir()
    broken = tmp_path / "cookiesFile" / "locked.json"
    broken.mkdir()
    account_api.remove_cookie_file({"filePath": "locked.json"})
    assert broken.exists()


def test_check_cookie_returns_false_when_file_missing(tmp_path):
    assert asyncio.run(auth.check_cookie(3, str(Path(tmp_path) / "missing.json"))) is False

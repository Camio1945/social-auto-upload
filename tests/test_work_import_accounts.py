"""账号解析：按平台取 cookie 文件，缺记录或缺文件时给出可读错误。"""

import pytest

from myUtils.work_import import accounts


@pytest.fixture
def cookies_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "BASE_DIR", tmp_path)
    directory = tmp_path / "cookiesFile"
    directory.mkdir()
    return directory


def _insert(sql, platform_type, name, file_path):
    sql("INSERT INTO user_name (userName) VALUES (?)", (name,))
    sql(
        "INSERT INTO user_info (type, filePath, userName) VALUES (?, ?, ?)",
        (platform_type, file_path, name),
    )


def test_load_account_prefers_named_account(sql, cookies_dir):
    (cookies_dir / "first.json").write_text("{}", encoding="utf-8")
    (cookies_dir / "second.json").write_text("{}", encoding="utf-8")
    _insert(sql, 3, "甲", "first.json")
    _insert(sql, 3, "乙", "second.json")

    path, name = accounts.load_account(3, "乙")

    assert path.name == "second.json"
    assert name == "乙"


def test_load_account_falls_back_to_first_account(sql, cookies_dir):
    (cookies_dir / "only.json").write_text("{}", encoding="utf-8")
    _insert(sql, 4, "小号", "only.json")

    path, name = accounts.load_account(4)

    assert path.name == "only.json"
    assert name == "小号"


def test_load_account_reports_missing_record(sql):
    with pytest.raises(accounts.AccountNotFound, match="还没有保存过账号"):
        accounts.load_account(3)


def test_load_account_reports_missing_cookie_file(sql, cookies_dir):
    _insert(sql, 3, "小号", "gone.json")

    with pytest.raises(accounts.AccountNotFound, match="cookie 文件不存在"):
        accounts.load_account(3)

"""保活的浏览器部分：打开页面、判定登录态、回写 Cookie。"""

import asyncio
import json
import sqlite3

from myUtils import keepalive


class _Context:
    def __init__(self, state):
        self._state = state

    async def add_init_script(self, *_args, **_kwargs):
        return None

    async def storage_state(self):
        return self._state


class _Browser:
    def __init__(self, state):
        self._state = state
        self.closed = False

    async def new_context(self, **_kwargs):
        return _Context(self._state)

    async def close(self):
        self.closed = True


class _Chromium:
    state = {}

    async def launch(self, **_kwargs):
        return _Browser(_Chromium.state)


class _Playwright:
    chromium = _Chromium()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False


def _patch_browser(monkeypatch, state):
    import patchright.async_api as api
    import utils.base_social_media as media

    async def passthrough(context, **_kwargs):
        return context

    _Chromium.state = state
    monkeypatch.setattr(api, "async_playwright", lambda: _Playwright())
    monkeypatch.setattr(media, "set_init_script", passthrough)

    async def no_page(_context):
        return None

    monkeypatch.setattr(keepalive, "_open_platform_page", no_page)


def test_touch_account_reports_cookie_refreshed(tmp_path, monkeypatch):
    cookie = tmp_path / "cookie.json"
    state = {"cookies": [{"name": "sid", "value": "1"}]}
    _patch_browser(monkeypatch, state)

    async def valid(_context):
        return None

    monkeypatch.setattr(keepalive, "_check_login", valid)

    valid_flag, message, wrote = asyncio.run(keepalive._touch_account(cookie))

    assert (valid_flag, wrote) == (True, True)
    assert "Cookie 已刷新" in message
    assert json.loads(cookie.read_text(encoding="utf-8")) == state


def test_touch_account_reports_unchanged_cookie(tmp_path, monkeypatch):
    cookie = tmp_path / "cookie.json"
    state = {"cookies": [{"name": "sid", "value": "1"}]}
    cookie.write_text(json.dumps(state), encoding="utf-8")
    _patch_browser(monkeypatch, state)

    async def valid(_context):
        return None

    monkeypatch.setattr(keepalive, "_check_login", valid)

    valid_flag, message, wrote = asyncio.run(keepalive._touch_account(cookie))

    assert (valid_flag, wrote) == (True, False)
    assert "Cookie 无变化" in message


def test_touch_account_reports_invalid_login(tmp_path, monkeypatch):
    cookie = tmp_path / "cookie.json"
    _patch_browser(monkeypatch, {"cookies": []})

    async def invalid(_context):
        raise keepalive.LoginInvalidError("视频号登录态无效，请重新登录后再试")

    monkeypatch.setattr(keepalive, "_check_login", invalid)

    valid_flag, message, wrote = asyncio.run(keepalive._touch_account(cookie))

    assert (valid_flag, wrote) == (False, False)
    assert "登录态无效" in message
    assert not cookie.exists()


def test_write_status_round_trips(sql):
    sql("INSERT INTO user_name (userName) VALUES ('视频号')")
    sql("INSERT INTO user_info (type, filePath, userName, status) VALUES (2, 'wx.json', '视频号', 1)")

    keepalive._write_status(1, False)

    assert sql("SELECT status FROM user_info WHERE id = 1")[0]["status"] == 0


def test_record_writes_next_run_and_message(db_path):
    keepalive._record({"result": "ok", "message": "一切正常"})

    config = keepalive.load_config()
    assert config["lastResult"] == "ok"
    assert config["lastMessage"] == "一切正常"
    assert config["nextRunAt"]


def test_ensure_table_is_idempotent(db_path):
    keepalive._table_ready = False
    keepalive._ensure_table()
    keepalive._ensure_table()

    conn = sqlite3.connect(db_path)
    tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    conn.close()
    assert ("app_config",) in tables

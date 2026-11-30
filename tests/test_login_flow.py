"""扫码登录流程：跳转判定、Cookie 落盘与账号记录写入。"""

import asyncio
import sqlite3
from pathlib import Path
from queue import Queue

import pytest

from myUtils import login


class _FakeFrame:
    def __init__(self):
        self.url = "https://old"


class _FakeLocator:
    async def get_attribute(self, _name):
        return "data:image/png;base64,xx"


class _FakePage:
    def __init__(self):
        self.url = "https://old"
        self.main_frame = _FakeFrame()
        self.closed = False
        self.handlers = {}
        self.mouse = _FakeMouse()

    def on(self, event, handler):
        self.handlers[event] = handler

    async def goto(self, _url, **_kwargs):
        return None

    def get_by_role(self, *_args, **_kwargs):
        return _FakeLocator()

    def get_by_text(self, *_args, **_kwargs):
        return _FakeLocator()

    def locator(self, *_args, **_kwargs):
        return _FakeLocator()

    async def close(self):
        self.closed = True


class _FakeMouse:
    async def wheel(self, *_args):
        return None


class _FakeContext:
    def __init__(self, path_holder):
        self._path = path_holder

    async def storage_state(self, path):
        self._path.append(Path(path))
        Path(path).write_text("{}", encoding="utf-8")

    async def close(self):
        return None


class _FakePageWithUrl(_FakePage):
    """跳转后 page.url 会变，模拟扫码成功。"""

    def on(self, event, handler):
        self.handlers[event] = handler
        if event == "framenavigated":
            self.url = "https://new"
            handler(self.main_frame)


def test_wait_for_redirect_times_out_and_reports(monkeypatch):
    monkeypatch.setattr(login, "LOGIN_TIMEOUT", 0.01)
    queue = Queue()

    result = asyncio.run(login._wait_for_redirect(_FakePage(), "https://old", queue))

    assert result is False
    assert queue.get() == "500"


def test_wait_for_redirect_succeeds_on_main_frame_change(monkeypatch):
    monkeypatch.setattr(login, "LOGIN_TIMEOUT", 0.5)
    queue = Queue()
    page = _FakePageWithUrl()

    result = asyncio.run(_long_wait(login._wait_for_redirect(page, "https://old", queue)))

    assert result is True


async def _long_wait(coro):
    """on_url_change 是另起的任务，需要让出一次事件循环再判定。"""
    task = asyncio.ensure_future(coro)
    await asyncio.sleep(0.01)
    return await task


def test_remove_cookie_handles_missing_and_broken(tmp_path, monkeypatch):
    monkeypatch.setattr(login, "BASE_DIR", tmp_path)
    (tmp_path / "cookiesFile").mkdir()

    login._remove_cookie("none.json")

    (tmp_path / "cookiesFile" / "ok.json").write_text("{}", encoding="utf-8")
    login._remove_cookie("ok.json")
    assert not (tmp_path / "cookiesFile" / "ok.json").exists()

    broken = tmp_path / "cookiesFile" / "dir.json"
    broken.mkdir()
    login._remove_cookie("dir.json")


def test_save_cookie_keeps_file_when_valid(tmp_path, monkeypatch):
    monkeypatch.setattr(login, "BASE_DIR", tmp_path)
    paths = []

    async def valid(_platform_type, _name):
        return True

    monkeypatch.setattr(login, "check_cookie", valid)
    name = asyncio.run(login._save_cookie(_FakeContext(paths), 3))

    assert name.endswith(".json")
    assert (tmp_path / "cookiesFile" / name).exists()


def test_save_cookie_deletes_file_when_invalid(tmp_path, monkeypatch):
    monkeypatch.setattr(login, "BASE_DIR", tmp_path)
    paths = []

    async def invalid(_platform_type, _name):
        return False

    monkeypatch.setattr(login, "check_cookie", invalid)

    assert asyncio.run(login._save_cookie(_FakeContext(paths), 3)) is None
    assert list((tmp_path / "cookiesFile").glob("*.json")) == []


@pytest.fixture
def account_table(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("INSERT INTO user_name (userName) VALUES ('小号')")
    conn.commit()
    conn.close()
    return db_path


def test_persist_account_inserts_new_row(account_table):
    login._persist_account(3, "小号", "new.json")

    conn = sqlite3.connect(account_table)
    row = conn.execute("SELECT type, filePath, status FROM user_info").fetchone()
    conn.close()
    assert row == (3, "new.json", 1)


def test_persist_account_updates_and_drops_old_cookie(account_table, tmp_path, monkeypatch):
    monkeypatch.setattr(login, "BASE_DIR", tmp_path)
    (tmp_path / "cookiesFile").mkdir()
    (tmp_path / "cookiesFile" / "old.json").write_text("{}", encoding="utf-8")

    conn = sqlite3.connect(account_table)
    conn.execute(
        "INSERT INTO user_info (type, filePath, userName, status) VALUES (3, 'old.json', '小号', 0)"
    )
    conn.commit()
    conn.close()

    login._persist_account(3, "小号", "new.json", account_id=1)

    conn = sqlite3.connect(account_table)
    row = conn.execute("SELECT filePath, status FROM user_info WHERE id = 1").fetchone()
    conn.close()
    assert row == ("new.json", 1)
    assert not (tmp_path / "cookiesFile" / "old.json").exists()


def test_persist_account_tolerates_unknown_account_id(account_table):
    login._persist_account(3, "小号", "new.json", account_id=99)

    conn = sqlite3.connect(account_table)
    assert conn.execute("SELECT COUNT(*) FROM user_info").fetchone()[0] == 0
    conn.close()


def test_run_login_success(monkeypatch, account_table):
    queue = Queue()

    async def prepare(_page):
        return "data:image/png;base64,xx"

    async def redirect_ok(_page, _url, _queue):
        return True

    async def cookie_ok(_context, _platform_type):
        return "saved.json"

    monkeypatch.setattr(login, "_wait_for_redirect", redirect_ok)
    monkeypatch.setattr(login, "_save_cookie", cookie_ok)
    monkeypatch.setattr(login, "_persist_account", lambda *_a, **_k: None)
    _patch_browser(monkeypatch)

    name = asyncio.run(login._run_login(3, "小号", queue, prepare, None))

    assert name == "saved.json"
    assert [queue.get(), queue.get()] == ["data:image/png;base64,xx", "200"]


def test_run_login_stops_when_redirect_fails(monkeypatch):
    queue = Queue()

    async def prepare(_page):
        return "data:image/png;base64,xx"

    async def redirect_fail(_page, _url, _queue):
        return False

    monkeypatch.setattr(login, "_wait_for_redirect", redirect_fail)
    _patch_browser(monkeypatch)

    assert asyncio.run(login._run_login(3, "小号", queue, prepare, None)) is None


def test_run_login_reports_invalid_cookie(monkeypatch):
    queue = Queue()

    async def prepare(_page):
        return "data:image/png;base64,xx"

    async def redirect_ok(_page, _url, _queue):
        return True

    async def cookie_fail(_context, _platform_type):
        return None

    monkeypatch.setattr(login, "_wait_for_redirect", redirect_ok)
    monkeypatch.setattr(login, "_save_cookie", cookie_fail)
    _patch_browser(monkeypatch)

    assert asyncio.run(login._run_login(3, "小号", queue, prepare, None)) is None
    assert queue.get() == "data:image/png;base64,xx"
    assert queue.get() == "500"


def _patch_browser(monkeypatch):
    async def passthrough(context, **_kwargs):
        return context

    monkeypatch.setattr(login, "async_playwright", _fake_playwright())
    monkeypatch.setattr(login, "set_init_script", passthrough)


def _fake_playwright():
    """替身：_run_login 里用到的 launch / new_context / new_page 全部返回假对象。"""

    class _Chromium:
        async def launch(self, **_kwargs):
            return _FakeBrowser()

    class _Playwright:
        chromium = _Chromium()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return False

    return lambda: _Playwright()


class _FakeBrowser:
    async def new_context(self, **_kwargs):
        return _FakeContextWithPage()

    async def close(self):
        return None


class _FakeContextWithPage:
    async def add_init_script(self, *_args, **_kwargs):
        return None

    async def new_page(self):
        return _FakePage()

    async def close(self):
        return None

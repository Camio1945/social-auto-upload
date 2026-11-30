"""用 Cookie 打开链接：域名白名单、账号解析与启动结果回传。"""

import asyncio
import types

import pytest

from myUtils import browser_open
from myUtils.work_import.accounts import AccountNotFound


@pytest.fixture(autouse=True)
def clean_open_keys():
    browser_open._open_keys.clear()
    yield
    browser_open._open_keys.clear()


def _patch_account(monkeypatch, cookie_path):
    monkeypatch.setattr(browser_open, "load_account", lambda *_args: (cookie_path, "小号"))


class _SilentSignal:
    """模拟「等到超时也没结果」：接口按「正在打开」返回。"""

    def __init__(self):
        self.error = ""
        self.ready = types.SimpleNamespace(wait=lambda _timeout: False)

    def start_ok(self):
        return None

    def fail(self, message):
        self.error = message


class _FakeThread:
    """不真正起线程，只按计划模拟「起来 / 起不来 / 卡住」。"""

    plan = staticmethod(lambda _target, _args: None)

    def __init__(self, target, args=(), daemon=None):
        self.target = target
        self.args = args
        self.daemon = daemon

    def start(self):
        type(self).plan(self.target, self.args)


@pytest.fixture
def fake_thread(monkeypatch):
    monkeypatch.setattr(browser_open.threading, "Thread", _FakeThread)
    return _FakeThread


@pytest.mark.parametrize(
    ("platform_type", "url"),
    [
        (3, "ftp://creator.douyin.com/x"),
        (3, "https:///no-host"),
        (9, "https://creator.douyin.com/x"),
        (3, "https://evil.com/x"),
        (3, "https://evildouyin.com/x"),
    ],
)
def test_check_url_rejects_unsupported_links(platform_type, url):
    with pytest.raises(browser_open.LinkNotSupported):
        browser_open._check_url(platform_type, url)


@pytest.mark.parametrize(
    ("platform_type", "url"),
    [
        (3, "https://creator.douyin.com/creator-micro/work-management/work-detail/1"),
        (2, "https://channels.weixin.qq.com/platform"),
        (4, "https://cp.kuaishou.com/article/comment?photoId=1"),
        (1, "https://www.xiaohongshu.com/explore/1"),
    ],
)
def test_check_url_accepts_platform_hosts(platform_type, url):
    browser_open._check_url(platform_type, url)


def test_platform_name_falls_back_to_number():
    assert browser_open.platform_name(3) == "抖音"
    assert browser_open.platform_name(99) == "平台99"


def test_resolve_account_explains_missing_cookie(monkeypatch):
    def missing(*_args):
        raise AccountNotFound("原始提示")

    monkeypatch.setattr(browser_open, "load_account", missing)

    with pytest.raises(AccountNotFound, match="没有找到抖音账号「小号」"):
        browser_open._resolve_account(3, "小号")
    with pytest.raises(AccountNotFound, match="抖音还没有保存过账号"):
        browser_open._resolve_account(3, "")


def test_start_signal_ignores_failure_after_ready():
    signal = browser_open._StartSignal()
    signal.start_ok()
    signal.fail("太晚了")

    assert signal.error == ""


def test_open_link_returns_after_launch(monkeypatch, tmp_path, fake_thread):
    _patch_account(monkeypatch, tmp_path / "cookie.json")
    _FakeThread.plan = staticmethod(lambda _target, args: args[3].start_ok())

    assert browser_open.open_link(3, "小号", "https://creator.douyin.com/x") == "小号"
    assert browser_open._open_keys


def test_open_link_raises_when_launch_fails(monkeypatch, tmp_path, fake_thread):
    _patch_account(monkeypatch, tmp_path / "cookie.json")

    _FakeThread.plan = staticmethod(lambda _target, args: args[3].fail("内核缺失"))

    with pytest.raises(browser_open.BrowserLaunchError, match="内核缺失"):
        browser_open.open_link(3, "小号", "https://creator.douyin.com/x")


def test_open_link_allows_slow_launch(monkeypatch, tmp_path, fake_thread):
    _patch_account(monkeypatch, tmp_path / "cookie.json")
    monkeypatch.setattr(browser_open, "_StartSignal", _SilentSignal)

    assert browser_open.open_link(3, "小号", "https://creator.douyin.com/x") == "小号"


def test_open_link_rejects_duplicate_link(monkeypatch, tmp_path, fake_thread):
    _patch_account(monkeypatch, tmp_path / "cookie.json")
    browser_open._open_keys.add((3, "小号", "https://creator.douyin.com/x"))

    with pytest.raises(browser_open.BrowserAlreadyOpen):
        browser_open.open_link(3, "小号", "https://creator.douyin.com/x")


def test_worker_releases_key_even_on_failure(monkeypatch):
    signal = browser_open._StartSignal()
    browser_open._open_keys.add((3, "小号", "url"))

    def boom(*_args):
        raise RuntimeError("浏览器内核缺失")

    monkeypatch.setattr(browser_open, "_open_and_hold", boom)

    browser_open._worker((3, "小号", "url"), "cookie.json", "url", signal)

    assert browser_open._open_keys == set()
    assert "浏览器启动失败" in signal.error


def test_open_and_hold_reports_load_error(monkeypatch):
    signal = browser_open._StartSignal()
    events = {"closed": False}

    class _Page:
        async def goto(self, *_args, **_kwargs):
            raise TimeoutError("页面太慢")

    class _Context:
        async def new_page(self):
            return _Page()

        async def add_init_script(self, *_args, **_kwargs):
            return None

    class _Browser:
        def on(self, _event, handler):
            handler(None)

        async def new_context(self, **_kwargs):
            return _Context()

        async def close(self):
            events["closed"] = True

    class _Chromium:
        async def launch(self, **_kwargs):
            return _Browser()

    class _Playwright:
        chromium = _Chromium()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return False

    import patchright.async_api as api

    monkeypatch.setattr(api, "async_playwright", lambda: _Playwright())
    monkeypatch.setattr(browser_open.asyncio, "Event", lambda: _ImmediateEvent())

    asyncio.run(browser_open._open_and_hold("cookie.json", "https://a", signal))

    assert signal.ready.is_set()
    assert events["closed"] is True


class _ImmediateEvent:
    """browser 一连接就当已关闭，避免用例真的等待。"""

    def set(self):
        return None

    async def wait(self):
        return None

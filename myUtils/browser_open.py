# -*- coding: utf-8 -*-
"""用账号已保存的 Cookie 在真实浏览器里打开任意链接。

默认浏览器里没有各平台的登录态，作品库里的链接直接点开会跳到登录页。这里复用发布
流程那套做法：拿 cookiesFile 里的 storage_state 启动一个有头 Chromium，用户看到的
就是已经登录的页面，可以正常查看评论。

两处刻意为之：
- Cookie 只读。窗口开久了会话可能自然过期，回写会把「已失效」覆盖到本地还能用的
  登录态上，得不偿失；需要续期交给保活那套逻辑。
- 打开动作放在后台线程，接口等浏览器起来就返回，窗口由用户自己关（关掉才释放占用）。
"""

from __future__ import annotations

import asyncio
import threading
from urllib.parse import urlparse

from myUtils.work_import.accounts import AccountNotFound, load_account

PLATFORM_NAMES = {1: "小红书", 2: "视频号", 3: "抖音", 4: "快手"}

# 只放行各平台自己的域名：接口对外可调用，不能变成「用本地 Cookie 打开任意网址」的通道
ALLOWED_HOSTS = {
    1: ("xiaohongshu.com", "xhslink.com"),
    2: ("weixin.qq.com",),
    3: ("douyin.com",),
    4: ("kuaishou.com",),
}

# 接口最多等这么久拿启动结果，超时就当「正在打开」，不让请求干等
LAUNCH_TIMEOUT_SECONDS = 20
PAGE_TIMEOUT_MS = 60000

_lock = threading.Lock()
_open_keys = set()  # (平台, 账号, 链接)：同一条链接不重复开窗口


class LinkNotSupported(ValueError):
    """平台未知，或链接不在该平台域名下。"""


class BrowserAlreadyOpen(RuntimeError):
    """这条链接已经有一个窗口在打开了。"""


class BrowserLaunchError(RuntimeError):
    """浏览器没起来（内核缺失、没有桌面环境等）。"""


def platform_name(platform_type):
    return PLATFORM_NAMES.get(platform_type, f"平台{platform_type}")


def _check_url(platform_type, url):
    """只接受 http(s) 且域名属于该平台的链接。"""
    parsed = urlparse(url or "")
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise LinkNotSupported("链接必须是 http:// 或 https:// 开头的完整地址")

    hosts = ALLOWED_HOSTS.get(platform_type)
    if not hosts:
        raise LinkNotSupported(f"暂不支持打开{platform_name(platform_type)}的链接")

    host = parsed.hostname.lower()
    if not any(host == suffix or host.endswith("." + suffix) for suffix in hosts):
        raise LinkNotSupported(f"该链接不属于{platform_name(platform_type)}，无法用账号 Cookie 打开")


def _resolve_account(platform_type, account_name):
    """返回 (cookie 文件, 账号名)；把平台编号换成用户能看懂的说法。"""
    try:
        return load_account(platform_type, account_name)
    except AccountNotFound:
        name = platform_name(platform_type)
        if account_name:
            raise AccountNotFound(
                f"没有找到{name}账号「{account_name}」的 Cookie，请先在账号管理里登录一次"
            ) from None
        raise AccountNotFound(f"{name}还没有保存过账号，请先在账号管理里登录一次") from None


class _StartSignal:
    """后台线程把「浏览器起来了」或「起不来」告诉接口线程。"""

    def __init__(self):
        self.ready = threading.Event()
        self.error = ""

    def start_ok(self):
        self.ready.set()

    def fail(self, message):
        if self.ready.is_set():
            return
        self.error = message
        self.ready.set()


async def _open_and_hold(cookie_path, url, signal):
    """开窗口 → 加载页面 → 等用户关闭；窗口一关就退出并释放占用。"""
    from patchright.async_api import async_playwright

    from conf import get_browser_options
    from utils.base_social_media import set_init_script

    options = {**get_browser_options(), "headless": False}
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(**options)
        try:
            context = await browser.new_context(storage_state=str(cookie_path), no_viewport=True)
            context = await set_init_script(context)
            page = await context.new_page()

            # 只认「整个浏览器退出」：用户在里面新开标签页时不该被这里关掉
            closed = asyncio.Event()
            browser.on("disconnected", lambda _: closed.set())

            signal.start_ok()
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=PAGE_TIMEOUT_MS)
            except Exception as exc:
                # 页面没加载出来窗口也留着，用户可以在里面自己重试
                print(f"⚠️ 链接加载失败（窗口保留）: {exc}")
            await closed.wait()
        finally:
            try:
                await browser.close()
            except Exception:
                # 用户已经关掉窗口时再 close 会报错，这里无需处理
                pass


def _worker(key, cookie_path, url, signal):
    try:
        asyncio.run(_open_and_hold(cookie_path, url, signal))
    except Exception as exc:
        print(f"⚠️ 打开链接失败: {exc}")
        signal.fail(f"浏览器启动失败：{exc}")
    finally:
        with _lock:
            _open_keys.discard(key)


def open_link(platform_type, account_name, url):
    """用该账号的 Cookie 打开链接，返回实际使用的账号名。

    浏览器由后台线程托管到用户关闭；启动失败会抛 BrowserLaunchError。
    """
    account_name = (account_name or "").strip()
    _check_url(platform_type, url)
    cookie_path, user_name = _resolve_account(platform_type, account_name)

    key = (platform_type, user_name, url)
    with _lock:
        if key in _open_keys:
            raise BrowserAlreadyOpen(f"{user_name} 的这条链接已经打开了，请先关掉那个窗口")
        _open_keys.add(key)

    signal = _StartSignal()
    threading.Thread(
        target=_worker, args=(key, cookie_path, url, signal), daemon=True
    ).start()

    if not signal.ready.wait(LAUNCH_TIMEOUT_SECONDS):
        # 还在启动：窗口起来后用户自己能看到，不必让请求干等
        return user_name
    if signal.error:
        raise BrowserLaunchError(signal.error)
    return user_name

# -*- coding: utf-8 -*-
"""支付宝生活号扫码登录、cookie 校验与统一入口。"""

from __future__ import annotations

import asyncio
import json as _json
import os
from pathlib import Path

from playwright.async_api import Page, TimeoutError as PWTimeoutError, async_playwright

from conf import LOCAL_CHROME_HEADLESS
from uploader.alipay_uploader.common import (
    ALIPAY_LIFE_ACCOUNT_URL,
    ALIPAY_PORTAL_HOME,
    _build_launch_kwargs,
    _build_login_result,
    _emit_qrcode_callback,
    _msg,
    _resolve_account_file,
    alipay_logger,
)
from utils.login_qrcode import (
    build_login_qrcode_path,
    decode_qrcode_from_path,
    print_terminal_qrcode,
    remove_qrcode_file,
)


async def _capture_alipay_qr(page: Page, account_file: str, previous_qrcode_path: Path | None = None) -> dict:
    """严格按支付宝登录页固定 DOM 截二维码（只认扫码 tab + barcode canvas）。"""
    login_iframe = page.locator('iframe[title="login"]')
    await login_iframe.first.wait_for(state="attached", timeout=30000)
    frame = page.frame_locator('iframe[title="login"]')

    try:
        await frame.locator("#J-loginMethod-tabs").first.wait_for(state="visible", timeout=15000)
        # 固定切到扫码 tab（若本来已是扫码，重复点击无副作用）
        await frame.locator("#J-loginMethod-tabs li[data-status='show_qr']").first.click(timeout=5000)
    except PWTimeoutError:
        # 兼容另一种渲染：直接落在扫码区（无 tabs）
        pass

    # 只认二维码容器，不认账密元素
    await frame.locator("#J-qrcode, #J-barcode-container").first.wait_for(state="visible", timeout=25000)
    await frame.locator("#J-barcode-container canvas.barcode, #J-barcode-container canvas").first.wait_for(
        state="visible", timeout=25000
    )

    # 账密区域在扫码模式下应隐藏
    try:
        login_panel = frame.locator("#J-login")
        if await login_panel.count():
            klass = await login_panel.first.get_attribute("class") or ""
            if "fn-hide" not in klass:
                raise RuntimeError("当前仍处于账密登录面板（#J-login 未隐藏）")
    except RuntimeError:
        raise
    except Exception:
        pass

    qrcode_path = build_login_qrcode_path(account_file)
    qrcode_path.parent.mkdir(parents=True, exist_ok=True)

    qr_canvas = frame.locator("#J-barcode-container canvas.barcode, #J-barcode-container canvas").first
    await qr_canvas.screenshot(path=str(qrcode_path), timeout=15000)

    qrcode_content = decode_qrcode_from_path(qrcode_path)
    if previous_qrcode_path and previous_qrcode_path != qrcode_path:
        if remove_qrcode_file(previous_qrcode_path):
            alipay_logger.info(_msg("🧹", f"临时二维码文件已清理: {previous_qrcode_path}"))
    alipay_logger.info(_msg("🖼️", f"二维码已保存到: {qrcode_path}"))
    if qrcode_content:
        print_terminal_qrcode(qrcode_content, qrcode_path, "支付宝APP")
    else:
        alipay_logger.warning(_msg("😵", f"终端没法完整显示二维码，请打开 {qrcode_path} 扫码"))
    return {"image_path": str(qrcode_path), "image_data_url": ""}


async def _wait_login_iframe(page: Page, attempts: int = 30):
    """等登录 iframe 注入，返回 (iframe, 是否等到)。"""
    login_iframe = page.locator('iframe[title="login"]')
    for _ in range(attempts):
        try:
            if await login_iframe.count():
                return login_iframe, True
        except Exception:
            pass
        await page.wait_for_timeout(1000)
    return login_iframe, False


async def _wait_alipay_login_done(page: Page, login_iframe, account_file, qrcode_info, poll_interval, max_checks):
    """轮询等待扫码登录完成。"""
    for _i in range(max_checks):  # 最多等 3~5 分钟
        if await _is_alipay_login_completed(page, login_iframe):
            alipay_logger.info(_msg("🥳", f"扫码成功，已经跳转到登录后页面: {page.url}"))
            return _build_login_result(True, "success", "支付宝扫码登录成功", account_file, qrcode_info, page.url)
        await page.wait_for_timeout(poll_interval * 1000)
    return _build_login_result(False, "timeout", "等待支付宝扫码登录超时", account_file, qrcode_info, page.url)


def _verify_saved_cookie(account_file: str, result: dict, qrcode_info: dict) -> dict:
    """登录结束，轻量确认 cookie 文件里有点东西；为空则改写结果。"""
    try:
        data = _json.load(open(account_file))
        if any(c.get("value") for c in data.get("cookies", [])):
            return result
        return _build_login_result(
            False,
            "cookie_invalid",
            "支付宝扫码流程结束，但 cookie 为空",
            account_file,
            qrcode_info,
            result["current_url"],
        )
    except Exception as exc:
        alipay_logger.warning(_msg("⚠️", f"cookie 文件校验异常（忽略，按成功处理）: {exc}"))
        return result


async def _prepare_login_page(page: Page, account_file: str, headless: bool, qrcode_callback):
    """打开后台页 → 等登录 iframe → 截二维码，返回 (iframe, qrcode_info)；等不到 iframe 返回 (None, None)。"""
    # 注意：不能用 set_init_script(stealth) —— 实验证明 stealth 会阻止支付宝登录 iframe 注入
    # 先进受保护的后台页，未登录会触发登录弹窗（iframe[title="login"]，异步注入约 2~4s）
    await page.goto(ALIPAY_PORTAL_HOME, timeout=60000, wait_until="domcontentloaded")
    if headless:
        alipay_logger.info(
            _msg("🧍", "无头登录中：二维码已存为图片，请在终端扫或打开图片扫码（或由发布进程推送到飞书）")
        )
    else:
        alipay_logger.info(_msg("🧍", "请在打开的浏览器中扫码登录支付宝生活号（登录完成后请勿手动关闭浏览器）"))

    login_iframe, iframe_ready = await _wait_login_iframe(page)
    if not iframe_ready:
        return None, None

    # 截图二维码（无头时给终端/飞书；有头时也截一份备用，不致命）
    qrcode_info = await _capture_alipay_qr(page, account_file)
    await _emit_qrcode_callback(qrcode_callback, qrcode_info)
    alipay_logger.info(_msg("🧍", "请扫码，正在耐心等待登录完成"))
    return login_iframe, qrcode_info


async def alipay_cookie_gen(
    account_file,
    qrcode_callback=None,
    poll_interval: int = 3,
    max_checks: int = 100,
    headless: bool = LOCAL_CHROME_HEADLESS,
):
    """打开浏览器，用户扫码登录支付宝生活号，登录成功后保存 cookie（镜像 douyin_cookie_gen）。

    二维码 png 落 cookies 目录（*login_qrcode*.png）供终端显示/告知位置；qrcode_callback 可选（如 relogin 推飞书）。
    headless=False 时也可直接在弹出的浏览器里扫码。
    返回 _build_login_result 结果 dict。
    """
    account_file = _resolve_account_file(account_file)
    Path(account_file).parent.mkdir(parents=True, exist_ok=True)
    qrcode_path = None
    qrcode_info: dict = {}
    page: Page | None = None
    result = _build_login_result(False, "failed", "支付宝登录失败", account_file)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**_build_launch_kwargs(headless=headless))
        context = await browser.new_context()
        try:
            page = await context.new_page()
            login_iframe, qrcode_info = await _prepare_login_page(page, account_file, headless, qrcode_callback)
            if login_iframe is None:
                await context.close()
                await browser.close()
                return _build_login_result(
                    False, "timeout", "等待登录弹窗超时（30s），放弃保存", account_file, current_url=page.url
                )

            qrcode_path = Path(qrcode_info["image_path"]) if qrcode_info.get("image_path") else None
            result = await _wait_alipay_login_done(
                page, login_iframe, account_file, qrcode_info, poll_interval, max_checks
            )
            if result["success"]:
                await asyncio.sleep(2)
                await context.storage_state(path=account_file)
                result = _verify_saved_cookie(account_file, result, qrcode_info)
        except Exception as exc:
            result = _build_login_result(False, "failed", str(exc), account_file, current_url=page.url if page else "")
        finally:
            await _cleanup_login(context, browser, qrcode_path, result)
    return result


async def _cleanup_login(context, browser, qrcode_path, result):
    """收尾：清理临时二维码、打印失败原因、关闭 context 与 browser。"""
    if remove_qrcode_file(qrcode_path):
        alipay_logger.info(_msg("🧹", f"临时二维码文件已清理: {qrcode_path}"))
    if not result["success"]:
        alipay_logger.error(_msg("😢", f"登录失败: {result['message']}"))
    await context.close()
    await browser.close()


async def _is_alipay_login_completed(page: Page, login_iframe) -> bool:
    # 登录成功判定：登录 iframe 消失（登录成功后 auth 页会跳走），且 URL 回到 c.alipay.com 后台不算登录页
    try:
        if await login_iframe.count() != 0:
            return False
        url = page.url
        if url.startswith("https://c.alipay.com/") and "login" not in url.lower():
            return True
    except Exception:
        return False
    return False


async def cookie_auth(account_file):
    account_file = _resolve_account_file(account_file)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**_build_launch_kwargs(headless=True))
        try:
            context = await browser.new_context(storage_state=account_file)
            page = await context.new_page()
            await page.goto(ALIPAY_LIFE_ACCOUNT_URL, timeout=60000, wait_until="domcontentloaded")
            await page.wait_for_timeout(5000)

            # 登录会整页跳 auth.alipay.com；仍停留在 c.alipay.com 且不在 login 页才算有效
            url = page.url
            if url.startswith("https://auth.alipay.com/") or "login" in url.lower():
                alipay_logger.info(_msg("🥹", "cookie 已失效（跳转到登录页）"))
                return False
            if await page.locator('iframe[title="login"]').count():
                alipay_logger.info(_msg("🥹", "cookie 已失效（出现登录弹窗）"))
                return False

            alipay_logger.success(_msg("🥳", "cookie 有效"))
            return True
        except Exception as exc:
            alipay_logger.warning(_msg("😵", f"cookie 校验时出错，按失效处理: {exc}"))
            return False
        finally:
            await browser.close()


async def alipay_setup(
    account_file, handle=False, return_detail=False, qrcode_callback=None, headless: bool = LOCAL_CHROME_HEADLESS
):
    account_file = _resolve_account_file(account_file)
    if not os.path.exists(account_file) or not await cookie_auth(account_file):
        if not handle:
            result = _build_login_result(False, "cookie_invalid", "cookie 文件不存在或已失效", account_file)
            return result if return_detail else False
        alipay_logger.info(_msg("🥹", "cookie 文件不存在或已失效，自动打开浏览器请扫码登录"))
        result = await alipay_cookie_gen(account_file, qrcode_callback=qrcode_callback, headless=headless)
        return result if return_detail else result["success"]

    result = _build_login_result(True, "cookie_valid", "cookie 有效", account_file)
    return result if return_detail else True

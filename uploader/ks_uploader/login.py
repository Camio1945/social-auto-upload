# -*- coding: utf-8 -*-
"""快手扫码登录、cookie 校验与统一入口。"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

from patchright.async_api import Page
from patchright.async_api import async_playwright

from conf import LOCAL_CHROME_HEADLESS, LOCAL_CHROME_PATH
from uploader.ks_uploader.common import (
    KUAISHOU_COOKIE_INVALID_SELECTOR,
    KUAISHOU_LOGIN_URL,
    KUAISHOU_UPLOAD_URL,
    _build_login_result,
    _emit_qrcode_callback,
    _msg,
    _print_ks_qrcode,
    kuaishou_logger,
)
from utils.base_social_media import set_init_script
from utils.files_times import get_absolute_path
from utils.login_qrcode import (
    build_login_qrcode_path,
    decode_qrcode_from_path,
    remove_qrcode_file,
    save_data_url_image,
)


async def _is_ks_cookie_invalid(page: Page, timeout: int = 5000) -> bool:
    try:
        await page.wait_for_selector(KUAISHOU_COOKIE_INVALID_SELECTOR, timeout=timeout)
        return True
    except Exception:
        return False


async def _extract_ks_qrcode_src(page: Page) -> str:
    login_form = page.locator("main#login-form").first
    await login_form.wait_for(state="visible", timeout=30000)

    qrcode_img = login_form.locator('div.qr-login img[alt="qrcode"]').first
    try:
        if not await qrcode_img.count() or not await qrcode_img.is_visible():
            platform_switch = login_form.locator("div.platform-switch").first
            await platform_switch.wait_for(state="visible", timeout=10000)
            await platform_switch.click()
            await asyncio.sleep(1)
    except Exception:
        platform_switch = login_form.locator("div.platform-switch").first
        await platform_switch.wait_for(state="visible", timeout=10000)
        await platform_switch.click()
        await asyncio.sleep(1)

    await qrcode_img.wait_for(state="visible", timeout=15000)

    qrcode_src = await qrcode_img.get_attribute("src")
    if not qrcode_src:
        raise RuntimeError("未获取到快手登录二维码地址")

    return qrcode_src


async def _save_ks_qrcode(
    page: Page, account_file: str, previous_qrcode_path: Path | None = None, qrcode_callback=None
) -> dict:
    qrcode_src = await _extract_ks_qrcode_src(page)
    qrcode_path = save_data_url_image(qrcode_src, build_login_qrcode_path(account_file, suffix="ks_login_qrcode"))

    if previous_qrcode_path and previous_qrcode_path != qrcode_path:
        if remove_qrcode_file(previous_qrcode_path):
            kuaishou_logger.info(_msg("🧹", f"临时二维码文件已清理: {previous_qrcode_path}"))

    kuaishou_logger.info(_msg("🖼️", f"二维码已经准备好啦，已保存到: {qrcode_path}"))
    qrcode_content = decode_qrcode_from_path(qrcode_path)
    if qrcode_content:
        _print_ks_qrcode(qrcode_content, qrcode_path)
    else:
        kuaishou_logger.warning(_msg("😵", f"终端没法完整显示二维码，请打开 {qrcode_path} 扫码"))

    qrcode_info = {
        "image_path": str(qrcode_path),
        "image_data_url": qrcode_src,
    }
    await _emit_qrcode_callback(qrcode_callback, qrcode_info)
    return qrcode_info


async def _is_ks_qrcode_expired(page: Page) -> bool:
    expired_box = page.locator("div.qrcode-status.qrcode-status-timeout").first
    try:
        if not await expired_box.count():
            return False
        return await expired_box.is_visible()
    except Exception:
        return False


async def _is_ks_login_page_gone(page: Page) -> bool:
    try:
        login_form = page.locator("main#login-form").first
        if not await login_form.count():
            return True
        return not await login_form.is_visible()
    except Exception:
        return True


async def cookie_auth(account_file):
    async with async_playwright() as playwright:
        if LOCAL_CHROME_PATH:
            browser = await playwright.chromium.launch(headless=True, executable_path=LOCAL_CHROME_PATH)
        else:
            browser = await playwright.chromium.launch(headless=True, channel="chromium")
        try:
            context = await browser.new_context(storage_state=account_file)
            context = await set_init_script(context)
            page = await context.new_page()
            await page.goto(KUAISHOU_UPLOAD_URL)
            await page.wait_for_timeout(3000)

            # 检查是否被重定向到登录页
            if "passport.kuaishou.com" in page.url:
                kuaishou_logger.info(_msg("🥹", "cookie 已失效（跳到登录页）"))
                return False

            # 检查是否停留在介绍页（未登录状态显示"立即登录"按钮）
            login_btn = page.get_by_text("立即登录")
            if await login_btn.count() > 0:
                kuaishou_logger.info(_msg("🥹", "cookie 已失效（介绍页）"))
                return False

            # 正向证明：上传按钮存在 = 真正已登录
            try:
                upload_btn = page.locator("button[class^='_upload-btn']")
                await upload_btn.wait_for(state="visible", timeout=10000)
                kuaishou_logger.success(_msg("🥳", "cookie 有效"))
                return True
            except Exception:
                # 兜底：旧版检测（"机构服务"元素出现在未登录介绍页）
                if await _is_ks_cookie_invalid(page):
                    kuaishou_logger.info(_msg("🥹", "cookie 已失效（机构服务页）"))
                    return False
                # 都没命中：保守判定为失效，避免假阳性
                kuaishou_logger.warning(_msg("😵", "无法确认 cookie 有效性，按失效处理"))
                return False
        except Exception as exc:
            kuaishou_logger.warning(_msg("😵", f"cookie 校验时出错，按失效处理: {exc}"))
            return False
        finally:
            await browser.close()


async def _open_login_context(playwright, headless: bool, cdp_url: str | None):
    """起浏览器与 context，返回 (browser, context, 是否需要自己关 context)。"""
    if cdp_url:
        browser = await playwright.chromium.connect_over_cdp(cdp_url)
        context = browser.contexts[0] if browser.contexts else await browser.new_context()
        return browser, context, False
    if LOCAL_CHROME_PATH:
        browser = await playwright.chromium.launch(headless=headless, executable_path=LOCAL_CHROME_PATH)
    else:
        browser = await playwright.chromium.launch(headless=headless, channel="chromium")
    return browser, await browser.new_context(), True


async def _result_after_scan(account_file: str, qrcode_info, url: str) -> dict:
    """扫码结束后校验 cookie，返回最终登录结果。"""
    if await cookie_auth(account_file):
        kuaishou_logger.success(_msg("🥳", "快手扫码登录成功，小人开心收工"))
        return _build_login_result(True, "success", "快手扫码登录成功", account_file, qrcode_info, url)
    kuaishou_logger.error(_msg("😢", "快手扫码完成了，但 cookie 校验失败"))
    return _build_login_result(
        False, "cookie_invalid", "快手扫码流程结束，但 cookie 校验失败", account_file, qrcode_info, url
    )


async def _refresh_ks_qrcode(page: Page, account_file: str, previous_path: Path | None, qrcode_callback):
    """二维码过期后点刷新并重新截图。"""
    kuaishou_logger.warning(_msg("😵", "二维码失效了，小人马上去刷新"))
    refresh_button = page.locator("p.qrcode-refresh").first
    if await refresh_button.count():
        await refresh_button.click()
        await asyncio.sleep(1)
    return await _save_ks_qrcode(page, account_file, previous_path, qrcode_callback=qrcode_callback)


async def _wait_ks_login(page, context, account_file, qrcode_info, poll_interval, max_checks, qrcode_callback):
    """轮询等待扫码登录完成（跳转发布页或登录表单消失）。"""
    qrcode_path = Path(qrcode_info["image_path"])
    for _ in range(max_checks):
        if page.url.startswith(KUAISHOU_UPLOAD_URL) or await _is_ks_login_page_gone(page):
            await context.storage_state(path=account_file)
            return await _result_after_scan(account_file, qrcode_info, page.url)

        if await _is_ks_qrcode_expired(page):
            qrcode_info = await _refresh_ks_qrcode(page, account_file, qrcode_path, qrcode_callback)
            qrcode_path = Path(qrcode_info["image_path"])

        await asyncio.sleep(poll_interval)

    return _build_login_result(False, "timeout", "等待快手扫码登录超时", account_file, qrcode_info, page.url)


async def _cleanup_ks_login(browser, context, qrcode_path, result, should_close_context: bool):
    if remove_qrcode_file(qrcode_path):
        kuaishou_logger.info(_msg("🧹", f"临时二维码文件已清理: {qrcode_path}"))
    if not result["success"]:
        kuaishou_logger.error(_msg("😢", f"登录失败: {result['message']}"))
    if should_close_context:
        await context.close()
    await browser.close()


async def get_ks_cookie(
    account_file,
    qrcode_callback=None,
    headless: bool = LOCAL_CHROME_HEADLESS,
    poll_interval: int = 3,
    max_checks: int = 100,
    cdp_url: str | None = None,
):
    if headless:
        kuaishou_logger.info(_msg("🖼️", "快手登录将以无头模式运行，小人会输出终端二维码并保存本地二维码图片"))

    async with async_playwright() as playwright:
        browser, context, should_close_context = await _open_login_context(playwright, headless, cdp_url)
        context = await set_init_script(context)
        page: Page | None = None
        qrcode_path = None
        result = _build_login_result(False, "failed", "快手登录失败", account_file)
        try:
            page = await context.new_page()
            await page.goto(KUAISHOU_LOGIN_URL)
            kuaishou_logger.info(_msg("🧍", "请在浏览器里扫码登录快手，小人正在耐心等待"))

            qrcode_info = await _save_ks_qrcode(page, account_file, qrcode_callback=qrcode_callback)
            qrcode_path = Path(qrcode_info["image_path"])
            result = await _wait_ks_login(
                page, context, account_file, qrcode_info, poll_interval, max_checks, qrcode_callback
            )
        except Exception as exc:
            result = _build_login_result(False, "failed", str(exc), account_file, current_url=page.url if page else "")
        finally:
            await _cleanup_ks_login(browser, context, qrcode_path, result, should_close_context)

    return result


async def ks_setup(
    account_file,
    handle=False,
    return_detail=False,
    qrcode_callback=None,
    headless: bool = LOCAL_CHROME_HEADLESS,
    cdp_url: str | None = None,
):
    account_file = get_absolute_path(account_file, "ks_uploader")
    if not os.path.exists(account_file) or not await cookie_auth(account_file):
        if not handle:
            result = _build_login_result(False, "cookie_invalid", "cookie文件不存在或已失效", account_file)
            return result if return_detail else False
        kuaishou_logger.info(_msg("🥹", "cookie 失效了，准备重新登录快手创作者平台"))
        result = await get_ks_cookie(account_file, qrcode_callback=qrcode_callback, headless=headless, cdp_url=cdp_url)
        return result if return_detail else result["success"]

    result = _build_login_result(True, "cookie_valid", "cookie有效", account_file)
    return result if return_detail else True

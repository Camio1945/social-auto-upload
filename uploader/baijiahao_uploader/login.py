# -*- coding: utf-8 -*-
"""百家号扫码登录、cookie 校验与统一入口。"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

from playwright.async_api import Page, async_playwright

from conf import LOCAL_CHROME_HEADLESS
from uploader.baijiahao_uploader.common import (
    BAIJIAHAO_HOME_URL,
    BAIJIAHAO_LOGIN_URL,
    QR_SELECTOR,
    _build_launch_kwargs,
    _build_login_result,
    _emit_qrcode_callback,
    _msg,
    _resolve_account_file,
    baijiahao_logger,
)
from utils.login_qrcode import (
    build_login_qrcode_path,
    decode_qrcode_from_path,
    print_terminal_qrcode,
    remove_qrcode_file,
)


async def _grab_qr(page: Page, account_file: str) -> dict:
    """截取百度 passport 扫码登录二维码。

    百家号登录页点「登录」后弹出百度统一登录框，其中二维码是 img[src] 指向
    passport.baidu.com 的图片 URL，可以直接下载或截图。
    """
    qr = page.locator(QR_SELECTOR).first
    await qr.wait_for(state="attached", timeout=60000)

    qrcode_path = build_login_qrcode_path(account_file)
    qrcode_path.parent.mkdir(parents=True, exist_ok=True)

    # 优先直接下载高清图片 URL
    src = await qr.get_attribute("src")
    if src and src.startswith("https://"):
        try:
            resp = await page.context.request.get(src)
            qrcode_path.write_bytes(await resp.body())
        except Exception:
            await qr.screenshot(path=str(qrcode_path))
    else:
        await qr.screenshot(path=str(qrcode_path))

    qrcode_content = decode_qrcode_from_path(qrcode_path)
    baijiahao_logger.info(_msg("🖼️", f"二维码已保存到: {qrcode_path}"))
    if qrcode_content:
        print_terminal_qrcode(qrcode_content, qrcode_path, "百度APP/手机百度")
    else:
        baijiahao_logger.warning(_msg("😵", f"终端没法完整显示二维码，请打开 {qrcode_path} 扫码"))
    return {"image_path": str(qrcode_path), "image_data_url": ""}


async def _is_login_completed(page: Page) -> bool:
    """判断百度登录是否完成：URL 离开 login 页 或 出现 BDUSS cookie。"""
    if "login" in page.url.lower():
        # 还在登录页，检查 cookies
        cookies = await page.context.cookies()
        if any(c.get("name") in ("BDUSS", "STOKEN") for c in cookies):
            return True
        return False
    # 跳走了说明登录成功
    return True


async def _open_login_dialog(page: Page, headless: bool):
    """打开百家号后台并弹出百度 passport 登录框。"""
    await page.goto(BAIJIAHAO_LOGIN_URL, timeout=60000, wait_until="domcontentloaded")
    await page.wait_for_timeout(4000)

    login_btn = page.get_by_text("登录", exact=True).first
    try:
        await login_btn.click(timeout=10000)
    except Exception:
        # 有些情况直接就在登录状态
        pass
    await page.wait_for_timeout(4000)

    if headless:
        baijiahao_logger.info(_msg("🧍", "无头登录中：二维码已存为图片，请用百度APP扫码"))
    else:
        baijiahao_logger.info(_msg("🧍", "请在打开的浏览器中扫码登录百家号"))


async def _wait_login_completed(page: Page, account_file: str, qrcode_info: dict, poll_interval: int, max_checks: int):
    """轮询等待扫码登录完成。"""
    for _ in range(max_checks):
        if await _is_login_completed(page):
            baijiahao_logger.info(_msg("🥳", f"扫码成功，当前页面: {page.url}"))
            return _build_login_result(True, "success", "百家号扫码登录成功", account_file, qrcode_info, page.url)
        await page.wait_for_timeout(poll_interval * 1000)
    return _build_login_result(False, "timeout", "等待百家号扫码登录超时", account_file, qrcode_info, page.url)


async def _save_session(context, account_file: str):
    """登录成功后稍等 cookie 落定再写入 storage_state。"""
    await asyncio.sleep(2)
    await context.storage_state(path=account_file)
    baijiahao_logger.success(_msg("🥳", f"cookie 已保存: {account_file}"))


async def baijiahao_cookie_gen(
    account_file,
    qrcode_callback=None,
    poll_interval: int = 3,
    max_checks: int = 120,
    headless: bool = LOCAL_CHROME_HEADLESS,
):
    """无头/有头扫码登录百家号，保存 cookie。

    流程：打开登录页 → 点「登录」按钮弹出百度 passport 登录框 → 截取二维码 → 等待扫码完成 → 保存 storage_state。
    返回标准 login result dict。
    """
    account_file = _resolve_account_file(account_file)
    Path(account_file).parent.mkdir(parents=True, exist_ok=True)
    qrcode_path = None
    qrcode_info: dict = {}
    page: Page | None = None
    result = _build_login_result(False, "failed", "百家号登录失败", account_file)

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**_build_launch_kwargs(headless=headless))
        context = await browser.new_context()
        try:
            page = await context.new_page()
            await _open_login_dialog(page, headless)

            qrcode_info = await _grab_qr(page, account_file)
            qrcode_path = Path(qrcode_info["image_path"]) if qrcode_info.get("image_path") else None
            await _emit_qrcode_callback(qrcode_callback, qrcode_info)
            baijiahao_logger.info(_msg("🧍", "请扫码，正在耐心等待登录完成"))

            result = await _wait_login_completed(page, account_file, qrcode_info, poll_interval, max_checks)
            if result["success"]:
                await _save_session(context, account_file)
        except Exception as exc:
            result = _build_login_result(
                False, "failed", str(exc), account_file, qrcode_info or None, current_url=page.url if page else ""
            )
        finally:
            if remove_qrcode_file(qrcode_path):
                baijiahao_logger.info(_msg("🧹", f"临时二维码文件已清理: {qrcode_path}"))
            if not result["success"]:
                baijiahao_logger.error(_msg("😢", f"登录失败: {result['message']}"))
            await context.close()
            await browser.close()
    return result


async def cookie_auth(account_file):
    """验证百家号 cookie 是否有效。访问后台首页，检测是否出现登录提示。"""
    account_file = _resolve_account_file(account_file)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**_build_launch_kwargs(headless=True))
        try:
            context = await browser.new_context(storage_state=account_file)
            page = await context.new_page()
            await page.goto(BAIJIAHAO_HOME_URL, timeout=60000, wait_until="domcontentloaded")
            await page.wait_for_timeout(5000)

            if await page.get_by_text("注册/登录百家号").count():
                baijiahao_logger.info(_msg("🥹", "cookie 已失效"))
                return False
            else:
                baijiahao_logger.success(_msg("🥳", "cookie 有效"))
                return True
        except Exception as exc:
            baijiahao_logger.warning(_msg("😵", f"cookie 校验出错，按失效处理: {exc}"))
            return False
        finally:
            await browser.close()


async def baijiahao_setup(
    account_file, handle=False, return_detail=False, qrcode_callback=None, headless: bool = LOCAL_CHROME_HEADLESS
):
    """统一入口：检查 cookie → 如无效且 handle=True 则触发扫码登录。"""
    account_file = _resolve_account_file(account_file)
    if not os.path.exists(account_file) or not await cookie_auth(account_file):
        if not handle:
            result = _build_login_result(False, "cookie_invalid", "cookie 文件不存在或已失效", account_file)
            return result if return_detail else False
        baijiahao_logger.info(_msg("🥹", "cookie 文件不存在或已失效，自动打开浏览器请扫码登录"))
        result = await baijiahao_cookie_gen(account_file, qrcode_callback=qrcode_callback, headless=headless)
        return result if return_detail else result["success"]

    result = _build_login_result(True, "cookie_valid", "cookie 有效", account_file)
    return result if return_detail else True

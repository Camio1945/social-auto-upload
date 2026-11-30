# -*- coding: utf-8 -*-
"""微博扫码登录、cookie 校验与统一入口。"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

from playwright.async_api import Page, async_playwright

from conf import LOCAL_CHROME_HEADLESS
from uploader.weibo_uploader.common import (
    WEIBO_HOME_URL,
    WEIBO_PASSPORT_QR_URL,
    _build_launch_kwargs,
    _build_login_result,
    _emit_qrcode_callback,
    _msg,
    _resolve_account_file,
    weibo_logger,
)
from utils.login_qrcode import build_login_qrcode_path, remove_qrcode_file


async def _find_qr_element(page: Page):
    """按可能的 DOM 结构找一个二维码元素，找不到返回 None。"""
    selectors = [
        'img[src*="qrcode"]',
        'img[src*="qr"]',
        'img[node-type="qrcode_img"]',
        '.qrcode img',
        'canvas',  # 部分版本用 canvas 绘制二维码
    ]
    for sel in selectors:
        loc = page.locator(sel).first
        if await loc.count():
            weibo_logger.info(_msg("🔍", f"找到二维码元素: {sel}"))
            return loc
    return None


async def _save_qr_image(page: Page, qr, qrcode_path: Path):
    """把二维码存成图片：img 优先直接下载原图，其余元素截图。"""
    if qr is None:
        await page.screenshot(path=str(qrcode_path))
        return
    tag = await qr.evaluate("el => el.tagName.toLowerCase()")
    if tag == "img":
        src = await qr.get_attribute("src")
        if src and src.startswith("http"):
            try:
                resp = await page.context.request.get(src)
                qrcode_path.write_bytes(await resp.body())
                return
            except Exception:
                pass
    await qr.screenshot(path=str(qrcode_path))


async def _grab_qr(page: Page, account_file: str) -> dict:
    """截取微博 passport 扫码登录二维码。

    微博 passport 登录页的二维码可能是 img 或 canvas，尝试多种选择器。
    """
    qr = await _find_qr_element(page)
    if qr is None:
        # 最后兜底：截取整个页面
        weibo_logger.warning(_msg("⚠️", "未找到二维码元素，截取页面截图"))

    qrcode_path = build_login_qrcode_path(account_file)
    qrcode_path.parent.mkdir(parents=True, exist_ok=True)
    if qr is not None:
        await qr.wait_for(state="visible", timeout=30000)
    await _save_qr_image(page, qr, qrcode_path)

    weibo_logger.info(_msg("🖼️", f"二维码已保存到: {qrcode_path}"))
    # 终端不渲染二维码，只给出文件位置，用微博APP打开图片扫码
    print(f"请打开 {qrcode_path}，用微博APP扫描该二维码登录")
    return {"image_path": str(qrcode_path), "image_data_url": ""}


async def _is_login_completed(page: Page) -> bool:
    """判断微博登录是否完成：URL 回到首页 且 出现用户头像/feed 流。"""
    url = page.url
    # 还在 login/passport 页面
    if "newlogin" in url or "passport" in url:
        return False
    # 检查是否回到首页且有用户态
    if "weibo.com" in url and "login" not in url:
        # 出现 feed 流或头像说明登录成功
        has_user = await page.locator('[class*="Nav_avatar"], [class*="woo-avatar"]').count()
        if has_user:
            return True
        # cookies 中有 SUB 说明登录成功
        cookies = await page.context.cookies()
        if any(c.get("name") == "SUB" for c in cookies):
            return True
    return False


async def _wait_weibo_login_done(page: Page, context, account_file, qrcode_info, poll_interval, max_checks):
    """轮询等待扫码登录完成（页面跳离 passport 或出现 SUB cookie）。"""
    for _ in range(max_checks):
        current_url = page.url
        if "passport" not in current_url and "weibo.com" in current_url:
            weibo_logger.info(_msg("🥳", f"扫码成功，跳转到: {current_url}"))
            return _build_login_result(True, "success", "微博扫码登录成功", account_file, qrcode_info, current_url)
        cookies = await context.cookies()
        if any(c.get("name") == "SUB" and c.get("value") for c in cookies):
            weibo_logger.info(_msg("🥳", f"扫码成功（检测到 SUB cookie），当前: {current_url}"))
            return _build_login_result(True, "success", "微博扫码登录成功", account_file, qrcode_info, current_url)
        await page.wait_for_timeout(poll_interval * 1000)
    return _build_login_result(False, "timeout", "等待微博扫码登录超时", account_file, qrcode_info, page.url)


async def _cleanup_login(context, browser, qrcode_path, result):
    """收尾：清理临时二维码、打印失败原因、关闭 context 与 browser。"""
    if remove_qrcode_file(qrcode_path):
        weibo_logger.info(_msg("🧹", f"临时二维码文件已清理: {qrcode_path}"))
    if not result["success"]:
        weibo_logger.error(_msg("😢", f"登录失败: {result['message']}"))
    await context.close()
    await browser.close()


async def weibo_cookie_gen(
    account_file,
    qrcode_callback=None,
    poll_interval: int = 3,
    max_checks: int = 120,
    headless: bool = LOCAL_CHROME_HEADLESS,
):
    """无头/有头扫码登录微博，保存 cookie。

    流程：直接打开微博 passport 扫码页 → 截取二维码 → 等待扫码完成（跳转回首页）→ 保存 storage_state。
    返回标准 login result dict。
    """
    account_file = _resolve_account_file(account_file)
    Path(account_file).parent.mkdir(parents=True, exist_ok=True)
    qrcode_path = None
    page: Page | None = None
    result = _build_login_result(False, "failed", "微博登录失败", account_file)

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**_build_launch_kwargs(headless=headless))
        context = await browser.new_context()
        try:
            page = await context.new_page()
            # 直接导航到 passport 扫码登录页，绕过首页的"登录"按钮（headless 下不可见）
            await page.goto(WEIBO_PASSPORT_QR_URL, timeout=60000, wait_until="domcontentloaded")
            await page.wait_for_timeout(5000)

            if headless:
                weibo_logger.info(_msg("🧍", "无头登录中：二维码已存为图片，请用微博APP扫码"))
            else:
                weibo_logger.info(_msg("🧍", "请在打开的浏览器中扫码登录微博"))

            # 截取二维码
            qrcode_info = await _grab_qr(page, account_file)
            qrcode_path = Path(qrcode_info["image_path"]) if qrcode_info.get("image_path") else None
            await _emit_qrcode_callback(qrcode_callback, qrcode_info)
            weibo_logger.info(_msg("🧍", "请扫码，正在耐心等待登录完成"))

            result = await _wait_weibo_login_done(page, context, account_file, qrcode_info, poll_interval, max_checks)
            if result["success"]:
                await asyncio.sleep(2)
                await context.storage_state(path=account_file)
                weibo_logger.success(_msg("🥳", f"cookie 已保存: {account_file}"))
        except Exception as exc:
            result = _build_login_result(False, "failed", str(exc), account_file, current_url=page.url if page else "")
        finally:
            await _cleanup_login(context, browser, qrcode_path, result)
    return result


async def cookie_auth(account_file):
    """验证微博 cookie 是否有效。访问首页，检测是否出现登录提示。"""
    account_file = _resolve_account_file(account_file)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**_build_launch_kwargs(headless=True))
        try:
            context = await browser.new_context(storage_state=account_file)
            page = await context.new_page()
            await page.goto(WEIBO_HOME_URL, timeout=60000, wait_until="domcontentloaded")
            await page.wait_for_timeout(5000)

            # 检查是否被跳转到登录页
            if "newlogin" in page.url or "passport" in page.url:
                weibo_logger.info(_msg("🥹", "cookie 已失效（跳转到登录页）"))
                return False

            # 检查是否有「登录」按钮（未登录态会显示）
            login_btn = page.get_by_text("登录", exact=True).first
            if await login_btn.count() and await login_btn.is_visible():
                weibo_logger.info(_msg("🥹", "cookie 已失效（出现登录按钮）"))
                return False

            weibo_logger.success(_msg("🥳", "cookie 有效"))
            return True
        except Exception as exc:
            weibo_logger.warning(_msg("😵", f"cookie 校验出错，按失效处理: {exc}"))
            return False
        finally:
            await browser.close()


async def weibo_setup(
    account_file, handle=False, return_detail=False, qrcode_callback=None, headless: bool = LOCAL_CHROME_HEADLESS
):
    """统一入口：检查 cookie → 如无效且 handle=True 则触发扫码登录。"""
    account_file = _resolve_account_file(account_file)
    if not os.path.exists(account_file) or not await cookie_auth(account_file):
        if not handle:
            result = _build_login_result(False, "cookie_invalid", "cookie 文件不存在或已失效", account_file)
            return result if return_detail else False
        weibo_logger.info(_msg("🥹", "cookie 文件不存在或已失效，自动打开浏览器请扫码登录"))
        result = await weibo_cookie_gen(account_file, qrcode_callback=qrcode_callback, headless=headless)
        return result if return_detail else result["success"]

    result = _build_login_result(True, "cookie_valid", "cookie 有效", account_file)
    return result if return_detail else True

# -*- coding: utf-8 -*-
"""微博发布页「合集」相关操作：开开关、找面板、选已有合集、新建合集。"""

from __future__ import annotations

import re

from playwright.async_api import Page, TimeoutError as PWTimeoutError

from uploader.weibo_uploader.common import _msg, weibo_logger


async def _open_collection_switch(page: Page) -> None:
    """打开「合集」开关，失败只告警（后面仍尝试找面板）。"""
    block = page.locator('div[class*="_switch_"]:has(div[class*="_tit1_"]:text-is("合集"))').first
    if not await block.count():
        block = page.locator('div:has(> div:text-is("合集")):has(label.woo-switch-main)').first
    try:
        switch_input = block.locator('label.woo-switch-main input.woo-switch-input').first
        try:
            already = await switch_input.is_checked()
        except Exception:
            already = False
        if already:
            return
        for sw in (
            block.locator('label.woo-switch-main span[role="switch"]').first,
            block.locator('label.woo-switch-main').first,
        ):
            try:
                await sw.click(timeout=6000)
            except Exception:
                try:
                    await sw.click(timeout=4000, force=True)
                except Exception:
                    continue
            await page.wait_for_timeout(1000)
            try:
                if await switch_input.is_checked():
                    return
            except Exception:
                return
    except Exception as exc:
        weibo_logger.warning(_msg("⚠️", f"打开合集开关异常，仍尝试找面板: {exc}"))


async def _find_collection_panel(page: Page):
    """找到合集面板，等不到返回 None。"""
    panel = page.locator('div[class*="_scroll_"]:has(div[class*="_add_"])').first
    if not await panel.count():
        panel = page.locator('div:has(> div[class*="_add_"]:has-text("新建合集"))').first
    try:
        await panel.wait_for(state="visible", timeout=8000)
    except PWTimeoutError:
        weibo_logger.warning(_msg("⚠️", "未见合集面板，跳过合集"))
        return None
    return panel


async def _pick_existing_collection(page: Page, panel, target: str) -> bool:
    """勾选名字匹配（去掉"(共N集)"后缀）的已有合集，返回是否勾上。"""
    rows = panel.locator('div[class*="_top2_"]')
    for i in range(await rows.count()):
        row = rows.nth(i)
        inp = row.locator('input[type="text"]').first
        if not await inp.count():
            continue
        val = (await inp.get_attribute("value")) or ""
        name = re.sub(r"\(共\d+集\)\s*$", "", val).strip()
        if name and name == target:
            await row.locator('label.woo-checkbox-main').first.click()
            await page.wait_for_timeout(400)
            weibo_logger.info(_msg("🥳", f"已选已有合集：{target}"))
            return True
    return False


async def _create_collection(page: Page, panel, target: str) -> None:
    """新建合集并填名（best-effort：失败只跳过合集，绝不中断发布）。"""
    try:
        if not await _open_new_collection_row(page, panel):
            weibo_logger.warning(_msg("⚠️", f"「新建合集」未出现输入行，跳过合集继续发布：{target[:12]}"))
            return
        new_inp = panel.locator('div[class*="_top2_"] input[type="text"]:not([disabled])').last
        await new_inp.click()
        await new_inp.fill(target[:12])
        await page.wait_for_timeout(500)
        weibo_logger.info(_msg("🥳", f"已新建合集：{target[:12]}"))
    except Exception as exc:
        weibo_logger.warning(_msg("⚠️", f"新建合集失败，跳过合集继续发布：{exc}"))


async def _open_new_collection_row(page: Page, panel) -> bool:
    """点「新建合集」，直到出现可编辑输入行，返回是否成功。

    「新建合集」整行 598px 宽、可点的"＋新建合集"文字在左侧；点整行几何中心会落到
    右侧空白、不触发。改为点内部"新建合集"文字 span（在左侧、必命中 onClick）。
    """
    add_btn = panel.locator('div[class*="_add_"]:has-text("新建合集")').first
    if not await add_btn.count():
        add_btn = page.locator('div:has-text("新建合集")').last
    add_target = add_btn.get_by_text("新建合集", exact=True).first
    if not await add_target.count():
        add_target = add_btn
    # 新建行的可编辑 input（已有行的 input 都带 disabled，新建行的没有）
    new_inp = panel.locator('div[class*="_top2_"] input[type="text"]:not([disabled])').last
    for _ in range(3):
        await _click_element_multi_way(add_target)
        await page.wait_for_timeout(800)
        if await new_inp.count() and await new_inp.is_visible():
            return True
    return False


async def _click_element_multi_way(locator) -> None:
    """普通点击 → 强制点击 → JS 点击，依次尝试。"""
    try:
        await locator.scroll_into_view_if_needed(timeout=2000)
    except Exception:
        pass
    try:
        await locator.click(timeout=4000)
        return
    except Exception:
        pass
    try:
        await locator.click(timeout=3000, force=True)
        return
    except Exception:
        pass
    try:
        await locator.evaluate("el => el.click()")
    except Exception:
        pass

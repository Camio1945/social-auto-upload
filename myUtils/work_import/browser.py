# -*- coding: utf-8 -*-
"""打开创作者后台的作品列表，并收集列表接口返回的原始数据。

三个平台的列表都是滚动加载的，接口互不相同但形态一致：命中特征的 JSON 响应里
带着一页作品。这里只负责「把响应抓回来」，字段解析交给各平台的 WorkSource。
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Callable

from patchright.async_api import Page
from patchright.async_api import async_playwright

from conf import get_browser_options
from utils.base_social_media import set_init_script


@dataclass(frozen=True)
class WorkSource:
    """一个平台的作品列表：页面地址、接口特征与解析方式。"""

    platform_type: int
    name: str
    url: str
    url_marker: str
    parse: Callable[[dict], list[dict]]
    total: Callable[[dict], int]


class PayloadCollector:
    """把命中特征 URL 的 JSON 响应排队拉下来。"""

    def __init__(self, url_marker: str):
        self.url_marker = url_marker
        self.payloads: list[dict] = []
        self._pending: list[asyncio.Task] = []

    def handle(self, response) -> None:
        if self.url_marker not in response.url:
            return
        self._pending.append(asyncio.create_task(self._capture(response)))

    async def _capture(self, response) -> None:
        try:
            body = await response.json()
        except Exception:
            return
        if isinstance(body, dict):
            self.payloads.append(body)

    async def settle(self) -> None:
        """等本轮的响应体全部读完，避免读到半截数据。"""
        if not self._pending:
            return
        await asyncio.gather(*self._pending, return_exceptions=True)
        self._pending.clear()

    def items(self, source: WorkSource) -> dict[str, dict]:
        """按作品 ID 合并多页结果，重复页自动去重。"""
        merged: dict[str, dict] = {}
        for payload in self.payloads:
            for item in source.parse(payload):
                if item.get("work_id"):
                    merged[item["work_id"]] = item
        return merged

    def total(self, source: WorkSource) -> int:
        values = [source.total(payload) for payload in self.payloads]
        values = [value for value in values if isinstance(value, int) and value > 0]
        return max(values) if values else 0


async def _scroll_to_bottom(page: Page) -> None:
    await page.mouse.wheel(0, 5000)
    await page.wait_for_timeout(2000)


async def _load_all_pages(page: Page, collector: PayloadCollector, source: WorkSource, rounds: int) -> None:
    """反复下拉直到抓够 total 条，或某一轮不再有新作品。"""
    await page.goto(source.url, wait_until="domcontentloaded", timeout=90000)
    await page.wait_for_timeout(6000)
    await collector.settle()

    for _ in range(rounds):
        loaded = len(collector.items(source))
        total = collector.total(source)
        if total and loaded >= total:
            return
        await _scroll_to_bottom(page)
        await collector.settle()
        if len(collector.items(source)) == loaded and total:
            print(f"{source.name}：接口只给到 {loaded}/{total} 条，停止翻页")
            return


async def collect_works(source: WorkSource, account_file, headless: bool = False, rounds: int = 10) -> list[dict]:
    """用已保存的 cookie 打开列表页，返回按发布时间正序排列的作品。"""
    options = get_browser_options()
    options["headless"] = headless

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(**options)
        try:
            context = await browser.new_context(storage_state=str(account_file), no_viewport=True)
            context = await set_init_script(context)
            page = await context.new_page()
            collector = PayloadCollector(source.url_marker)
            page.on("response", collector.handle)
            await _load_all_pages(page, collector, source, rounds)
            items = collector.items(source)
        finally:
            await browser.close()
    return sorted(items.values(), key=lambda item: item.get("published_ts") or 0)

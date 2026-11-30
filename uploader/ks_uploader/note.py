# -*- coding: utf-8 -*-
"""快手图文（笔记）发布。"""

from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path

from patchright.async_api import Page
from patchright.async_api import Playwright
from patchright.async_api import async_playwright

from conf import DEBUG_MODE, LOCAL_CHROME_HEADLESS
from uploader.ks_uploader.base import KSBaseUploader
from uploader.ks_uploader.common import (
    KUAISHOU_MANAGE_URL_PATTERN,
    KUAISHOU_PUBLISH_STRATEGY_SCHEDULED,
    KUAISHOU_UPLOAD_URL,
    KUAISHOU_UPLOAD_URL_PATTERN,
    _dismiss_know_button,
    _focus_desc_editor,
    _launch_browser,
    _msg,
    _type_hashtags,
    kuaishou_logger,
)
from utils.base_social_media import set_init_script


class KSNote(KSBaseUploader):
    def __init__(
        self,
        image_paths,
        note,
        tags,
        publish_date: datetime | int,
        account_file,
        title: str | None = None,
        publish_strategy: str | None = None,
        debug: bool = DEBUG_MODE,
        headless: bool = LOCAL_CHROME_HEADLESS,
    ):
        super().__init__(
            publish_date=publish_date,
            account_file=account_file,
            publish_strategy=publish_strategy,
            debug=debug,
            headless=headless,
        )
        self.image_paths = image_paths
        self.note = note or ""
        self.title = title or (self.note[:20] if self.note else "")
        self.tags = tags or []

    async def validate_upload_args(self):
        await self.validate_base_args()
        if not self.title or not str(self.title).strip():
            raise ValueError("快手图文上传时，title 是必须的")
        if not self.image_paths:
            raise ValueError("快手图文上传时，图片是必须的")

        if isinstance(self.image_paths, (str, Path)):
            self.image_paths = [self.image_paths]

        normalized_image_paths = []
        for image_path in self.image_paths:
            normalized_image_paths.append(str(self.validate_image_file(image_path)))
        self.image_paths = normalized_image_paths

    async def upload_note_content(self, page: Page) -> None:
        """图文发布：切 tab → 传图 → 填文案 → 等传完 → 发布。"""
        kuaishou_logger.info(_msg("🏃", f"小人开始搬运图文，共 {len(self.image_paths)} 张图片"))
        await self._switch_to_note_tab(page)
        await self._upload_note_images(page)
        await self._fill_note_text(page)
        await self._wait_note_upload_finished(page)
        if self.publish_strategy == KUAISHOU_PUBLISH_STRATEGY_SCHEDULED and self.publish_date != 0:
            await self.set_schedule_time(page, self.publish_date)
        await self._publish_note(page)

    async def _switch_to_note_tab(self, page: Page) -> None:
        kuaishou_logger.info(_msg("🔀", "小人正在切换到图文发布"))
        await page.locator('div[role="tablist"] div[role="tab"]:has-text("图文")').click()
        await page.wait_for_timeout(1000)

    async def _upload_note_images(self, page: Page) -> None:
        kuaishou_logger.info(_msg("📤", "小人正在上传图片"))
        upload_button = page.locator("button[class^='_upload-btn']").filter(has_text="上传图片")
        await upload_button.wait_for(state="visible", timeout=10000)

        async with page.expect_file_chooser() as fc_info:
            await upload_button.click()
        file_chooser = await fc_info.value
        await file_chooser.set_files(self.image_paths)

        await _dismiss_know_button(page)
        await self.close_guide_overlay(page)

    async def _fill_note_text(self, page: Page) -> None:
        kuaishou_logger.info(_msg("✍️", "小人开始填写图文内容和话题"))
        await _focus_desc_editor(page)
        await page.keyboard.press("Backspace")
        await page.keyboard.press("Control+KeyA")
        await page.keyboard.press("Delete")
        await page.keyboard.type(self.note)
        await page.keyboard.press("Enter")
        await _type_hashtags(page, self.tags)

    async def _wait_note_upload_finished(self, page: Page) -> None:
        """轮询图文上传状态，超过最大重试次数只告警不中断。"""
        max_retries = 60
        retry_count = 0
        while retry_count < max_retries:
            try:
                if await page.locator("text=上传中").count() == 0:
                    kuaishou_logger.success(_msg("🥳", "图文素材已经传完啦"))
                    return
                if retry_count % 5 == 0:
                    kuaishou_logger.info(_msg("🏃", "小人正在努力上传图文素材"))
                if await page.locator("text=上传失败").count():
                    kuaishou_logger.warning(_msg("😵", "图文素材上传摔了一跤，小人马上重新上传"))
                    await page.locator('div.progress-div [class^="upload-btn-input"]').set_input_files(self.image_paths)
                await asyncio.sleep(2)
            except Exception as exc:
                kuaishou_logger.warning(_msg("😵", f"检查图文上传状态时出错，小人继续重试: {exc}"))
                await asyncio.sleep(2)
            retry_count += 1
        kuaishou_logger.warning(_msg("😵", "超过最大重试次数，图文上传可能未完成"))

    async def _publish_note(self, page: Page) -> None:
        """点发布并等跳转（图文无限重试，直到成功）。"""
        while True:
            try:
                publish_button = page.get_by_text("发布", exact=True)
                if await publish_button.count() > 0:
                    await publish_button.click()

                await asyncio.sleep(1)
                confirm_button = page.get_by_text("确认发布")
                if await confirm_button.count() > 0:
                    await confirm_button.click()

                await page.wait_for_url(KUAISHOU_MANAGE_URL_PATTERN, timeout=5000)
                kuaishou_logger.success(_msg("🥳", "图文发布成功，小人开心收工"))
                return
            except Exception as exc:
                kuaishou_logger.info(_msg("🏃", f"小人正在冲刺发布图文: {exc}"))
                if self.debug:
                    await page.screenshot(full_page=True)
                await asyncio.sleep(1)

    async def upload(self, playwright: Playwright) -> None:
        kuaishou_logger.info(_msg("🧍", "小人先检查 cookie、图片和发布时间"))
        await self.validate_upload_args()
        kuaishou_logger.info(_msg("🥳", "图文上传前检查通过"))

        browser = await _launch_browser(playwright, self.headless, self.local_executable_path)
        context = await browser.new_context(storage_state=self.account_file, no_viewport=True)
        context = await set_init_script(context)

        upload_success = False
        try:
            page = await context.new_page()
            await page.goto(KUAISHOU_UPLOAD_URL)
            kuaishou_logger.info(_msg("🧭", "小人正在赶往快手图文发布页"))
            await page.wait_for_url(KUAISHOU_UPLOAD_URL_PATTERN)
            await self.upload_note_content(page)
            upload_success = True
        finally:
            await self.finish_session(browser, context, upload_success)

    async def main(self):
        async with async_playwright() as playwright:
            await self.upload(playwright)

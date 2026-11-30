# -*- coding: utf-8 -*-
"""快手视频发布。"""

from __future__ import annotations

import asyncio
from datetime import datetime

from patchright.async_api import Page
from patchright.async_api import Playwright
from patchright.async_api import async_playwright

from conf import DEBUG_MODE, LOCAL_CHROME_HEADLESS
from myUtils import publish_capture
from uploader.ks_uploader.base import KSBaseUploader
from uploader.ks_uploader.common import (
    KUAISHOU_MANAGE_URL_PATTERN,
    KUAISHOU_PUBLISH_ATTEMPTS,
    KUAISHOU_PUBLISH_STRATEGY_SCHEDULED,
    KUAISHOU_UPLOAD_TIMEOUT_SECONDS,
    KUAISHOU_UPLOAD_URL,
    KUAISHOU_UPLOAD_URL_PATTERN,
    _click_publish_and_confirm,
    _dismiss_know_button,
    _focus_desc_editor,
    _launch_browser,
    _msg,
    _type_hashtags,
    kuaishou_logger,
)
from utils.base_social_media import set_init_script


class KSVideo(KSBaseUploader):
    def __init__(
        self,
        title,
        file_path,
        tags,
        publish_date: datetime | int,
        account_file,
        publish_strategy: str | None = None,
        debug: bool = DEBUG_MODE,
        headless: bool = LOCAL_CHROME_HEADLESS,
        thumbnail_path=None,
        desc: str | None = None,
        collection_name: str | None = None,
    ):
        super().__init__(
            publish_date=publish_date,
            account_file=account_file,
            publish_strategy=publish_strategy,
            debug=debug,
            headless=headless,
        )
        self.title = title
        self.file_path = file_path
        self.tags = tags or []
        self.thumbnail_path = thumbnail_path
        self.desc = desc or ""
        self.collection_name = collection_name

    async def apply_collection(self, page: Page) -> None:
        """在发布表单页选择"加入合集"下拉框（Ant Design Select，label 属性=合集名）。

        锚点用 label 文字"加入合集"精确定位紧邻的 ant-select 容器，避免误选页面上
        其它下拉框（服务类型/关联热点/作者声明/添加地点，同页面还有好几个 ant-select）。
        找不到匹配名字的合集选项时按 Escape 收起下拉，保持未选状态直接发布（界面允许留空，
        不阻断主发布流程）。
        """
        if not self.collection_name:
            return
        try:
            trigger = (
                page.locator('label:text-is("加入合集")')
                .locator("xpath=following-sibling::div[contains(@class,'ant-select')]")
                .first
            )
            if await trigger.count() == 0:
                kuaishou_logger.warning(_msg("😵", "未找到\"加入合集\"下拉框，跳过归集"))
                return
            await trigger.locator(".ant-select-selector").click(timeout=8000)
            await page.wait_for_timeout(800)

            option = page.locator(f'div.ant-select-item-option[label="{self.collection_name}"]')
            if await option.count() == 0:
                kuaishou_logger.warning(
                    _msg("😵", f"合集下拉框未找到「{self.collection_name}」，跳过归集，保持未选状态")
                )
                await page.keyboard.press("Escape")
                await page.wait_for_timeout(300)
                return

            await option.first.click(timeout=8000)
            await page.wait_for_timeout(500)
            kuaishou_logger.success(_msg("🥳", f"已选择合集：{self.collection_name}"))
        except Exception as exc:
            kuaishou_logger.warning(_msg("😵", f"选择合集失败，跳过归集继续发布: {exc}"))
            try:
                await page.keyboard.press("Escape")
            except Exception:
                pass

    async def validate_upload_args(self):
        await self.validate_base_args()
        if not self.title or not str(self.title).strip():
            raise ValueError("快手视频上传时，title 是必须的")
        self.file_path = str(self.validate_video_file(self.file_path))
        if self.thumbnail_path:
            self.thumbnail_path = str(self.validate_image_file(self.thumbnail_path))

    async def handle_upload_error(self, page: Page):
        kuaishou_logger.warning(_msg("😵", "视频上传摔了一跤，小人马上重新上传"))
        await page.locator('div.progress-div [class^="upload-btn-input"]').set_input_files(self.file_path)

    async def set_thumbnail(self, page: Page):
        if not self.thumbnail_path:
            return

        kuaishou_logger.info(_msg("🖼️", "小人准备设置封面"))

        cover_label = page.locator("span").filter(has_text="封面设置")
        await cover_label.wait_for(state="visible", timeout=30000)
        await cover_label.locator("xpath=../following-sibling::div[1]").locator('div').nth(0).click()

        modal = page.locator('div[role="document"].ant-modal')
        await modal.wait_for(state="visible", timeout=30000)

        upload_cover_tab = modal.get_by_text("上传封面", exact=True)
        await upload_cover_tab.wait_for(state="visible", timeout=10000)
        await upload_cover_tab.click()

        file_input = modal.locator('input[type="file"]')
        await file_input.wait_for(state="attached", timeout=30000)
        await file_input.set_input_files(self.thumbnail_path)
        await asyncio.sleep(1)

        confirm_button = modal.get_by_role("button", name="确认", exact=True)
        await confirm_button.wait_for(state="visible", timeout=10000)
        await confirm_button.click()

        await modal.wait_for(state="hidden", timeout=30000)
        kuaishou_logger.success(_msg("🥳", "封面已经设置完成"))

    async def upload(self, playwright: Playwright) -> None:
        kuaishou_logger.info(_msg("🧍", "小人先检查 cookie、视频文件、封面和发布时间"))
        await self.validate_upload_args()
        kuaishou_logger.info(_msg("🥳", "上传前检查通过"))

        browser = await _launch_browser(playwright, self.headless, self.local_executable_path)
        context = await browser.new_context(storage_state=self.account_file, no_viewport=True)
        context = await set_init_script(context)

        upload_success = False
        try:
            page = await context.new_page()
            publish_capture.attach(page)
            await self._open_publish_page(page)
            await self._upload_video_file(page)
            await self._fill_desc_and_tags(page)
            await self._wait_upload_finished(page)
            await self.set_thumbnail(page)
            await self.apply_collection(page)
            if self.publish_strategy == KUAISHOU_PUBLISH_STRATEGY_SCHEDULED and self.publish_date != 0:
                await self.set_schedule_time(page, self.publish_date)
            await self._publish_with_retries(page)
            upload_success = True
        finally:
            await self.finish_session(browser, context, upload_success)

    async def _open_publish_page(self, page: Page) -> None:
        """打开发布页并等它真正就绪。"""
        await page.goto(KUAISHOU_UPLOAD_URL)
        kuaishou_logger.info(_msg("🏃", f"小人开始搬运视频: {self.title}.mp4"))
        kuaishou_logger.info(_msg("🧭", "小人正在赶往快手上传主页"))
        await page.wait_for_url(KUAISHOU_UPLOAD_URL_PATTERN)

    async def _upload_video_file(self, page: Page) -> None:
        """点上传按钮，通过文件选择器塞视频，并关掉引导提示。"""
        upload_button = page.locator("button[class^='_upload-btn']")
        await upload_button.wait_for(state="visible", timeout=10000)

        async with page.expect_file_chooser() as fc_info:
            await upload_button.click()
        file_chooser = await fc_info.value
        await file_chooser.set_files(self.file_path)

        await asyncio.sleep(2)
        await _dismiss_know_button(page)
        await self.close_guide_overlay(page)

    async def _fill_desc_and_tags(self, page: Page) -> None:
        """填描述与话题（Joyride 可能在文件上传后才弹出，需再关一次）。"""
        kuaishou_logger.info(_msg("✍️", "小人开始填描述和话题"))
        await self.close_guide_overlay(page)
        await _focus_desc_editor(page)
        await page.keyboard.press("Backspace")
        await page.keyboard.press("Control+KeyA")
        await page.keyboard.press("Delete")
        await page.keyboard.type(self.desc or self.title)
        await page.keyboard.press("Enter")
        await _type_hashtags(page, self.tags)

    async def _wait_upload_finished(self, page: Page) -> None:
        """轮询「上传中」文案直到消失，超时抛错。"""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + KUAISHOU_UPLOAD_TIMEOUT_SECONDS
        retry_count = 0
        while loop.time() < deadline:
            try:
                if await page.locator("text=上传中").count() == 0:
                    kuaishou_logger.success(_msg("🥳", "视频已经传完啦"))
                    return
                if retry_count % 5 == 0:
                    kuaishou_logger.info(_msg("🏃", "小人正在努力上传视频"))
                if await page.locator("text=上传失败").count():
                    await self.handle_upload_error(page)
                await asyncio.sleep(2)
            except Exception as exc:
                kuaishou_logger.warning(_msg("😵", f"检查上传状态时出错，小人继续重试: {exc}"))
                await asyncio.sleep(2)
            retry_count += 1
        raise TimeoutError(f"等待快手视频上传完成超时（>{KUAISHOU_UPLOAD_TIMEOUT_SECONDS}秒），已停止发布")

    async def _publish_with_retries(self, page: Page) -> None:
        """点发布并等跳转，最多重试 KUAISHOU_PUBLISH_ATTEMPTS 次。"""
        last_error = None
        for attempt in range(1, KUAISHOU_PUBLISH_ATTEMPTS + 1):
            try:
                await _click_publish_and_confirm(page)
                await page.wait_for_url(KUAISHOU_MANAGE_URL_PATTERN, timeout=5000)
                kuaishou_logger.success(_msg("🥳", "视频发布成功，小人开心收工"))
                await publish_capture.flush()
                return
            except Exception as exc:
                last_error = exc
                kuaishou_logger.info(
                    _msg("🏃", f"小人正在冲刺发布视频（{attempt}/{KUAISHOU_PUBLISH_ATTEMPTS}）: {exc}")
                )
                if self.debug:
                    await page.screenshot(full_page=True)
                await asyncio.sleep(1)
        raise RuntimeError(f"快手发布连续失败 {KUAISHOU_PUBLISH_ATTEMPTS} 次，已停止重试: {last_error}")

    async def main(self):
        async with async_playwright() as playwright:
            await self.upload(playwright)

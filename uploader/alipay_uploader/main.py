# -*- coding: utf-8 -*-
"""支付宝生活号视频上传。

登录（扫码 / cookie 校验 / setup）在 login.py，共用常量与工具在 common.py，
「确认发布」的点击与诊断在 submit.py；这里保留上传类并转出登录入口。
"""

from __future__ import annotations

import asyncio
import os
import time

from playwright.async_api import Page, Playwright, async_playwright

from conf import LOCAL_CHROME_HEADLESS, LOCAL_CHROME_PATH
from uploader.alipay_uploader.common import (
    ALIPAY_LIFE_ACCOUNT_URL,
    _build_launch_kwargs,
    _msg,
    _resolve_account_file,
    alipay_logger,
    format_title_with_tags,
)
from uploader.alipay_uploader.login import alipay_cookie_gen, alipay_setup, cookie_auth
from uploader.alipay_uploader.submit import PublishSubmitter
from uploader.base_video import BaseVideoUploader

__all__ = [
    "AlipayVideo",
    "alipay_cookie_gen",
    "alipay_setup",
    "cookie_auth",
    "alipay_logger",
    "format_title_with_tags",
]


class AlipayVideo(BaseVideoUploader):
    def __init__(
        self,
        title,
        file_path,
        tags,
        account_file,
        desc: str | None = None,
        thumbnail_path: str | None = None,
        collection_name: str | None = None,
        debug: bool = True,
        headless: bool = LOCAL_CHROME_HEADLESS,
    ):
        self.title = title
        self.file_path = file_path
        self.tags = tags or []
        self.account_file = _resolve_account_file(account_file)
        self.desc = desc or ""
        self.thumbnail_path = thumbnail_path
        self.collection_name = collection_name
        self.debug = debug
        self.headless = headless
        self.local_executable_path = LOCAL_CHROME_PATH
        self.max_title_length = 30

    async def validate_upload_args(self):
        if not os.path.exists(self.account_file):
            raise RuntimeError(f"cookie文件不存在，请先完成支付宝生活号登录: {self.account_file}")
        if not await cookie_auth(self.account_file):
            raise RuntimeError(f"cookie文件已失效，请先完成支付宝生活号登录: {self.account_file}")
        if not self.title or not str(self.title).strip():
            raise ValueError("视频模式下，title 是必须的")
        self.file_path = str(self.validate_video_file(self.file_path))
        if self.thumbnail_path:
            self.thumbnail_path = str(self.validate_image_file(self.thumbnail_path))

    async def open_upload_page(self, page: Page) -> None:
        # 进内容创作平台首页，点"发布视频"卡片（JS 跳转）进入短视频发布表单
        await page.goto(ALIPAY_LIFE_ACCOUNT_URL, timeout=120000, wait_until="domcontentloaded")
        try:
            await page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass

        publish_entry = page.locator('a:has-text("发布视频推荐分辨率720p及以上，建议1080p")').first
        try:
            await publish_entry.wait_for(state="visible", timeout=30000)
            await publish_entry.click()
        except Exception as exc:
            alipay_logger.warning(_msg("😵", f"点击「发布视频」入口失败: {exc}"))
            raise

        await page.wait_for_url("**/content-creation/publish/short-video**", timeout=60000)

    async def upload_video_file(self, page: Page, file_path: str) -> None:
        file_input = page.locator('input[type="file"]').first
        await file_input.wait_for(state="attached", timeout=30000)
        await file_input.set_input_files(file_path)
        alipay_logger.info(_msg("🏃", f"已选择视频文件: {file_path}"))

    async def fill_title_and_tags(self, page: Page) -> None:
        title_field = page.get_by_placeholder("一个好的标题，能获得更多人的喜欢哦").first
        await title_field.wait_for(state="visible", timeout=30000)
        value = format_title_with_tags(self.title, self.tags, max_length=self.max_title_length)
        await title_field.fill(value)
        alipay_logger.info(_msg("🏷️", f"标题已填写（含标签共 {len(value)} 字）: {value}"))

    async def fill_description(self, page: Page) -> None:
        if not self.desc:
            return
        desc_field = page.get_by_placeholder("填写作品描述，让你的作品更容易被看到").first
        await desc_field.fill(self.desc)
        alipay_logger.info(_msg("🏷️", f"作品描述已填写: {self.desc[:40]}"))

    async def upload_thumbnail(self, page: Page) -> None:
        if not self.thumbnail_path:
            return
        try:
            # 1) 点发布表单的"上传封面"入口，弹出"截取封面"弹窗
            cover_el = page.get_by_text("上传封面", exact=True).first
            await cover_el.scroll_into_view_if_needed()
            await cover_el.click(timeout=10000)
            await page.wait_for_timeout(2000)

            modal_body = page.locator(".antd5-modal-body").last

            # 2) 弹窗首次是"截取封面/上传封面"两入口；点"上传封面"展开图片上传区
            inner = modal_body.get_by_text("上传封面", exact=True).first
            if await inner.count():
                await inner.click(timeout=8000)
                await page.wait_for_timeout(1500)

            # 3) 点"上传图片"打开图片选择器
            upload_img_btn = modal_body.get_by_role("button", name="上传图片").first
            await upload_img_btn.wait_for(state="visible", timeout=10000)
            await upload_img_btn.click()
            await page.wait_for_timeout(1500)

            # 4) 设置图片到新出现的图片 file input
            img_input = page.locator('input[type="file"][accept*="jpg"], input[type="file"][accept*="png"]').first
            await img_input.wait_for(state="attached", timeout=10000)
            await img_input.set_input_files(self.thumbnail_path)
            await page.wait_for_timeout(3000)

            # 5) 裁剪弹窗里点"完 成"
            done_btn = page.get_by_role("button", name="完 成").first
            if not await done_btn.count():
                done_btn = page.get_by_role("button", name="完成").first
            await done_btn.wait_for(state="visible", timeout=15000)
            await done_btn.click()
            await page.wait_for_timeout(800)
            alipay_logger.success(_msg("🖼️", "封面已上传"))
        except Exception as exc:
            alipay_logger.warning(_msg("😵", f"封面上传失败，跳过继续: {exc}"))

    async def apply_collection(self, page: Page) -> None:
        if not self.collection_name:
            return
        try:
            # antd5-select：点击合集下拉的可点开关（compilation input 的父容器），展开选项
            compilation = page.locator('input[id*="_compilationInfo"]').first
            await compilation.scroll_into_view_if_needed()
            select = compilation.locator("xpath=../../..").first
            if not await select.count():
                select = page.locator('.antd5-select:has(.antd5-select-selection-placeholder)').first
            await select.click(timeout=8000)
            await page.wait_for_timeout(2000)

            # 只在选项里精确找映射合集名；找不到就不归集（用户后续手工建合集后会自动选中）
            options = page.locator('[role="option"]')
            target = options.filter(has_text=self.collection_name).first
            if await target.count():
                try:
                    await target.click(timeout=5000, force=True)
                except Exception:
                    await target.scroll_into_view_if_needed()
                    await target.click(timeout=5000)
                await page.wait_for_timeout(800)
                alipay_logger.success(_msg("🥳", f"已选择合集：{self.collection_name}"))
                return

            alipay_logger.warning(_msg("😵", f"账号中无「{self.collection_name}」合集，跳过归集"))
            await page.keyboard.press("Escape")
        except Exception as exc:
            alipay_logger.warning(_msg("😵", f"选择合集失败，跳过归集继续发布: {exc}"))

    async def check_ai_label(self, page: Page) -> None:
        # 作者声明是 radio 组（默认"内容无需标注"NO_STATEMENT），用 radio.check() 选中"内容由AI生成"(A_AG3)
        ai_label = page.locator('label.antd5-radio-wrapper', has_text="内容由AI生成").first
        try:
            if await ai_label.count():
                radio = ai_label.locator('input[type="radio"]').first
                await radio.scroll_into_view_if_needed()
                await radio.check(timeout=5000)
                await page.wait_for_timeout(500)
                alipay_logger.success(_msg("🏷️", "已勾选「内容由AI生成」"))
        except Exception as exc:
            alipay_logger.warning(_msg("😵", f"勾选「内容由AI生成」失败: {exc}"))

    async def wait_for_upload_complete(self, page: Page, timeout: int = 1800) -> None:
        # 等待"确认发布"按钮变为可点击（视频上传+转码完成）
        publish_btn = page.get_by_role("button", name="确认发布").first
        start = time.monotonic()
        while True:
            if time.monotonic() - start > timeout:
                raise TimeoutError(f"等待视频上传/转码超时（>{timeout}s），确认发布按钮始终不可用")
            try:
                if not await publish_btn.count():
                    await asyncio.sleep(2)
                    continue
                if await publish_btn.is_disabled():
                    alipay_logger.info(_msg("🏃", "正在上传/转码视频中..."))
                    await asyncio.sleep(2)
                    continue
                alipay_logger.success(_msg("🥳", "视频上传完毕"))
                return
            except Exception:
                alipay_logger.info(_msg("🏃", "正在上传/转码视频中..."))
                await asyncio.sleep(2)

    async def submit_publish(self, page: Page) -> None:
        """点「确认发布」并等结果；网络诊断与重试细节在 submit.PublishSubmitter 里。"""
        await PublishSubmitter(page).submit()

    async def upload(self, playwright: Playwright) -> None:
        alipay_logger.info(_msg("🧍", "先检查 cookie 和视频文件"))
        await self.validate_upload_args()
        alipay_logger.info(_msg("🥳", "上传前检查通过"))

        browser = await playwright.chromium.launch(**_build_launch_kwargs(headless=self.headless))
        context = await browser.new_context(storage_state=self.account_file)
        await context.grant_permissions(["geolocation"])
        # 注意：不能用 set_init_script(stealth) —— 会阻止支付宝内容创作平台(qiankun 微应用)渲染

        try:
            page = await context.new_page()
            await self.open_upload_page(page)
            alipay_logger.info(_msg("🏃", f"开始上传视频: {self.title}"))

            await self.upload_video_file(page, self.file_path)
            await self.fill_title_and_tags(page)
            await self.fill_description(page)
            await self.upload_thumbnail(page)
            await self.apply_collection(page)
            await self.check_ai_label(page)
            await self.wait_for_upload_complete(page)
            await self.submit_publish(page)

            await context.storage_state(path=self.account_file)
            alipay_logger.success(_msg("🥳", "cookie 更新完毕"))
        finally:
            await context.close()
            await browser.close()

    async def alipay_upload_video(self):
        async with async_playwright() as playwright:
            await self.upload(playwright)

    async def main(self):
        await self.alipay_upload_video()

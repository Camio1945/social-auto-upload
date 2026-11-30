# -*- coding: utf-8 -*-
"""抖音视频发布。"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime

from patchright.async_api import Page
from patchright.async_api import Playwright
from patchright.async_api import async_playwright

from conf import BASE_DIR, DEBUG_MODE, LOCAL_CHROME_HEADLESS
from myUtils import publish_capture
from uploader.douyin_uploader.base import DouYinBaseUploader
from uploader.douyin_uploader.cover import ThumbnailMixin
from uploader.douyin_uploader.common import (
    DOUYIN_PUBLISH_STRATEGY_IMMEDIATE,
    DOUYIN_PUBLISH_STRATEGY_SCHEDULED,
)
from uploader.douyin_uploader.common import (
    _close_quietly,
    _launch_options,
    _msg,
    _native_click,
    _read_verify_code,
    douyin_logger,
)
from utils.base_social_media import set_init_script


class DouYinVideo(ThumbnailMixin, DouYinBaseUploader):
    MAX_UPLOAD_RETRIES = 3

    def __init__(
        self,
        title,
        file_path,
        tags,
        publish_date: datetime | int,
        account_file,
        thumbnail_landscape_path=None,
        productLink="",
        productTitle="",
        thumbnail_portrait_path=None,
        desc: str | None = None,
        collection_name: str | None = None,
        publish_strategy: str = DOUYIN_PUBLISH_STRATEGY_IMMEDIATE,
        debug: bool = DEBUG_MODE,
        headless: bool = LOCAL_CHROME_HEADLESS,
        declaration: str | None = None,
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
        self.tags = tags
        self.thumbnail_landscape_path = thumbnail_landscape_path
        self.thumbnail_portrait_path = thumbnail_portrait_path
        self.productLink = productLink
        self.productTitle = productTitle
        self.desc = desc or ""
        self.collection_name = collection_name
        self.declaration = declaration.strip() if declaration and declaration.strip() else None

    async def apply_self_declaration(self, page: Page) -> None:
        if not self.declaration:
            return
        if not await self.set_self_declaration(page, self.declaration):
            raise RuntimeError(f"自主声明「{self.declaration}」设置失败，拒绝继续发布")

    async def _clear_blocking_overlays(self, page: Page) -> None:
        """清除会拦截点击的浮层：填完话题后残留的话题/@提及下拉(publish-mention-wrapper)
        及其所在 semi-portal、其它非模态 semi-portal(tooltip/popover)、shepherd 引导层，
        并让当前输入框失焦。合集/声明下拉自身的 portal 是"点开后"才创建，故此处清理不误伤。

        根因见 recorder.log 2026-08-10 05:31：apply_collection 点合集下拉时，
        publish-mention-wrapper / semi-portal 拦截 pointer events → click 超时 → 归集被跳过。
        """
        try:
            await page.keyboard.press("Escape")
        except Exception:
            pass
        try:
            await page.evaluate(
                """() => {
                    if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
                    document.querySelectorAll('.shepherd-element,.shepherd-modal-overlay-container').forEach(e=>e.remove());
                    document.querySelectorAll('[class*="mention-wrapper"]').forEach(e=>{ const p=e.closest('.semi-portal'); (p||e).remove(); });
                    // 关闭残留的非模态 Semi 浮层 portal（保留模态框，如声明弹窗）
                    document.querySelectorAll('.semi-portal').forEach(e=>{ if(!e.querySelector('.semi-modal, .semi-modal-content')) e.remove(); });
                }"""
            )
        except Exception:
            pass
        await page.wait_for_timeout(400)

    async def apply_collection(self, page: Page) -> None:
        """在发布表单页"添加合集"区选择目标合集（Semi Design select，字节组件库）。

        结构与快手（Ant Design）不同：合集名是纯文本 span.option-title-*，无 label 属性，
        用文本精确匹配。触发器用专属 class .select-collection-* 定位（页面唯一，第一级
        "合集/系列"类型下拉与此无关，不会误选）。找不到匹配合集时按 Escape 收起下拉，
        保持未选状态直接发布（界面允许留空，不阻断主发布流程）。
        """
        if not self.collection_name:
            return
        try:
            # 关键修复：填完话题后残留的话题/@提及下拉(publish-mention-wrapper)及 semi-portal
            # 浮层盖在"添加合集"下拉上，普通 click 全点在遮罩上→超时→归集被跳过。先清浮层再点。
            await self._clear_blocking_overlays(page)

            trigger = page.locator('[class*="select-collection-"]').first
            if await trigger.count() == 0:
                douyin_logger.warning(_msg("😵", "未找到\"添加合集\"下拉框，跳过归集"))
                return
            selection = trigger.locator(".semi-select-selection")
            try:
                await selection.click(timeout=5000)
            except Exception:
                await self._clear_blocking_overlays(page)
                await _native_click(page, selection)
            await page.wait_for_timeout(800)

            option = page.locator(".semi-select-option.collection-option").filter(
                has=page.locator(f'[class*="option-title-"]:text-is("{self.collection_name}")')
            )
            if await option.count() == 0:
                douyin_logger.warning(_msg("😵", f"合集下拉框未找到「{self.collection_name}」，跳过归集，保持未选状态"))
                await page.keyboard.press("Escape")
                await page.wait_for_timeout(300)
                return

            try:
                await option.first.click(timeout=5000)
            except Exception:
                await _native_click(page, option.first)
            await page.wait_for_timeout(500)
            douyin_logger.success(_msg("🥳", f"已选择合集：{self.collection_name}"))
        except Exception as exc:
            douyin_logger.warning(_msg("😵", f"选择合集失败，跳过归集继续发布: {exc}"))
            try:
                await page.keyboard.press("Escape")
            except Exception:
                pass

    async def _submit_sms_verify_code(self, page: Page, sms_input, code: str, code_file: str) -> bool:
        douyin_logger.info(_msg("✍️", f"已获取验证码，准备填入: {code}"))
        await sms_input.click()
        await sms_input.fill(code)
        douyin_logger.info(_msg("✅", "验证码已填入输入框"))
        await page.wait_for_timeout(500)

        verify_btn = page.locator('div.uc-ui-verify_sms-verify_button:has-text("验证")').first
        if await verify_btn.count() and await verify_btn.is_visible():
            try:
                await verify_btn.click(force=True)
                douyin_logger.success(_msg("✅", "已点击「验证」按钮(force)"))
            except Exception:
                await page.eval_on_selector('div.uc-ui-verify_sms-verify_button', 'el => el.click()')
                douyin_logger.success(_msg("✅", "已点击「验证」按钮(JS)"))
        else:
            verify_by_text = page.get_by_text("验证", exact=True).first
            if await verify_by_text.count():
                await verify_by_text.click(force=True)
                douyin_logger.success(_msg("✅", "已点击「验证」按钮(text)"))
            else:
                douyin_logger.warning(_msg("⚠️", "未找到验证按钮，尝试按Enter"))
                await page.keyboard.press("Enter")

        if os.path.exists(code_file):
            os.remove(code_file)
            douyin_logger.info(_msg("🧹", "验证码文件已清理"))

        await page.wait_for_timeout(3000)
        douyin_logger.info(_msg("🔄", "验证码处理完成，继续发布流程"))
        return True

    async def validate_upload_args(self):
        await self.validate_base_args()
        if not self.title or not str(self.title).strip():
            raise ValueError("视频模式下，title 是必须的")

        self.file_path = str(self.validate_video_file(self.file_path))
        if self.thumbnail_landscape_path:
            self.thumbnail_landscape_path = str(self.validate_image_file(self.thumbnail_landscape_path))
        if self.thumbnail_portrait_path:
            self.thumbnail_portrait_path = str(self.validate_image_file(self.thumbnail_portrait_path))

    async def handle_upload_error(self, page):
        douyin_logger.warning(_msg("😵", "视频上传摔了一跤，小人马上重新上传"))
        await page.locator('div.progress-div [class^="upload-btn-input"]').set_input_files(self.file_path)

    async def handle_auto_video_cover(self, page):
        if await page.get_by_text("请设置封面后再发布").first.is_visible():
            douyin_logger.info(_msg("🧍", "发布前还得先把封面弄好"))
            recommend_cover = page.locator('[class^="recommendCover-"]').first
            if await recommend_cover.count():
                douyin_logger.info(_msg("🏃", "小人去选第一个推荐封面"))
                try:
                    await recommend_cover.click()
                    await asyncio.sleep(1)
                    confirm_text = "是否确认应用此封面？"
                    if await page.get_by_text(confirm_text).first.is_visible():
                        douyin_logger.info(_msg("🪟", f"弹出确认框了: {confirm_text}"))
                        await page.get_by_role("button", name="确定").click()
                        douyin_logger.info(_msg("🥳", "推荐封面已经应用"))
                        await asyncio.sleep(1)
                    douyin_logger.info(_msg("🥳", "封面选择流程完成"))
                    return True
                except Exception as e:
                    douyin_logger.warning(_msg("😵", f"推荐封面没选成功: {e}"))
        return False

    async def upload(self, playwright: Playwright) -> None:
        douyin_logger.info(_msg("🧍", "小人先检查 cookie、视频文件、封面和发布时间"))
        await self.validate_upload_args()
        douyin_logger.info(_msg("🥳", "上传前检查通过"))

        browser = await playwright.chromium.launch(
            **_launch_options(headless=self.headless, extra_args=["--no-sandbox"])
        )
        context = await browser.new_context(
            storage_state=f"{self.account_file}",
            permissions=["geolocation"],
            no_viewport=True,
        )
        # 注意：这里不能注入 stealth —— 实测它会让发布页的 byte-uploader 创建
        # blob: Worker 被页面 CSP 拦截，视频一直停在「0% 文件解析中」，随后报上传失败。
        context = await set_init_script(context, enable_stealth=False)

        try:
            await self._run_publish_flow(context)
        finally:
            # 中途任何一步失败都必须收掉浏览器进程，否则失败后窗口/进程会一直留着
            await _close_quietly(context)
            await _close_quietly(browser)

    async def _run_publish_flow(self, context) -> None:
        page = await context.new_page()
        publish_capture.attach(page)
        await self._open_upload_page(page)
        await self._pick_video_file(page)
        await self._wait_publish_page_ready(page)

        await asyncio.sleep(1)
        douyin_logger.info(_msg("✍️", "小人开始填标题、描述和话题"))
        await self.fill_title_and_description(page, self.title, self.desc, self.tags)
        douyin_logger.info(_msg("🏷️", f"小人一共贴了 {len(self.tags)} 个话题"))

        await self._wait_video_uploaded(page)
        await self._apply_product_link(page)
        await self._apply_declaration(page)
        # 先归集：此时尚未打开封面弹窗，避免 dy-creator-content-portal 封面浮层拦截合集下拉
        # （实测：封面弹窗在 headless 下常滞留"检测中"未关闭，会盖住"添加合集"下拉）
        await self.apply_collection(page)
        # 再设封面（放最后，关掉弹窗，避免残留浮层挡住发布按钮）
        await self.set_thumbnail(page)
        await self._enable_third_part(page)

        if self.publish_strategy == DOUYIN_PUBLISH_STRATEGY_SCHEDULED and self.publish_date != 0:
            await self.set_schedule_time_douyin(page, self.publish_date)

        await self._publish_until_done(page)
        await context.storage_state(path=self.account_file)
        douyin_logger.success(_msg("🥳", "cookie 更新完毕"))
        await asyncio.sleep(2)

    @staticmethod
    async def _open_upload_page(page: Page) -> None:
        await page.goto(
            "https://creator.douyin.com/creator-micro/content/upload", wait_until="domcontentloaded", timeout=90000
        )
        douyin_logger.info(_msg("🏃", "小人开始搬运视频"))
        douyin_logger.info(_msg("🧭", "小人正在赶往上传主页"))
        await page.wait_for_url("https://creator.douyin.com/creator-micro/content/upload", timeout=90000)
        # 进入页面后可能弹身份验证（短信验证码）或被踢到登录页
        await page.wait_for_timeout(2000)

    async def _pick_video_file(self, page: Page) -> None:
        """找到上传 input 并塞视频（用精确选择器避免匹配到登录表单的 input）。"""
        upload_input = page.locator("input.upload-btn-input, div[class^='container'] input[accept]").first
        if not await upload_input.count():
            # 兜底：排除登录页的 input
            upload_input = page.locator(
                "div[class^='container'] input[type='file'], div[class^='container'] input.upload-input"
            ).first
        if not await upload_input.count():
            # 最终兜底
            upload_input = page.locator("div[class^='container'] input").first
        await upload_input.wait_for(state="attached", timeout=60000)
        await upload_input.set_input_files(self.file_path)

    @staticmethod
    async def _wait_publish_page_ready(page: Page) -> None:
        """等进入视频发布页（两个版本路径）。"""
        while True:
            try:
                await page.wait_for_url(
                    "https://creator.douyin.com/creator-micro/content/publish?enter_from=publish_page",
                    timeout=3000,
                )
                douyin_logger.info(_msg("🥳", "已经进入 version_1 发布页面"))
                return
            except Exception:
                try:
                    await page.wait_for_url(
                        "https://creator.douyin.com/creator-micro/content/post/video?enter_from=publish_page",
                        timeout=3000,
                    )
                    douyin_logger.info(_msg("🥳", "已经进入 version_2 发布页面"))
                    return
                except Exception:
                    douyin_logger.debug(_msg("🧍", "还没进到视频发布页面，小人继续等一会"))
                    await asyncio.sleep(0.5)

    async def _wait_video_uploaded(self, page: Page) -> None:
        """等「重新上传」出现（= 传完）；连续失败超限直接停。"""
        upload_retries = 0
        while True:
            try:
                if await page.locator('[class^="long-card"] div:has-text("重新上传")').count() > 0:
                    douyin_logger.success(_msg("🥳", "视频已经传完啦"))
                    return
                douyin_logger.info(_msg("🏃", "小人正在努力上传视频"))
                await asyncio.sleep(2)
                if await page.locator('div.progress-div > div:has-text("上传失败")').count():
                    upload_retries += 1
                    if upload_retries > self.MAX_UPLOAD_RETRIES:
                        # 浏览器资源由 upload() 的 finally 统一回收
                        raise RuntimeError(f"视频上传连续失败 {self.MAX_UPLOAD_RETRIES} 次，已停止重试")
                    douyin_logger.error(_msg("😵", f"检测到上传失败（第 {upload_retries} 次），小人准备重试"))
                    await self.handle_upload_error(page)
            except RuntimeError:
                raise
            except Exception:
                douyin_logger.debug(_msg("🧍", "小人还在等视频上传完成"))
                await asyncio.sleep(2)

    async def _apply_product_link(self, page: Page) -> None:
        if not (self.productLink and self.productTitle):
            return
        douyin_logger.info(_msg("🛒", "小人正在设置商品链接"))
        await self.set_product_link(page, self.productLink, self.productTitle)
        douyin_logger.info(_msg("🥳", "商品链接设置完成"))

    async def _apply_declaration(self, page: Page) -> None:
        """自主声明：默认选「内容为个人观点或见解」（用户指定），调用方显式传入其他声明文本时以其为准。"""
        if not self.declaration:
            self.declaration = "内容为个人观点或见解"
        await self.apply_self_declaration(page)

    @staticmethod
    async def _enable_third_part(page: Page) -> None:
        """打开「作品同步到第三方」开关（存在且未开启时）。"""
        third_part_element = '[class^="info"] > [class^="first-part"] div div.semi-switch'
        if not await page.locator(third_part_element).count():
            return
        if "semi-switch-checked" in await page.eval_on_selector(third_part_element, "div => div.className"):
            return
        await page.locator(third_part_element).locator("input.semi-switch-native-control").click()

    async def _publish_until_done(self, page: Page) -> None:
        """反复点发布直到跳转作品管理页；期间处理短信验证码与自动封面。"""
        sms_prompt_logged = False
        while True:
            try:
                # 移除会拦截发布按钮点击的新手引导/话题下拉浮层
                await page.evaluate(
                    "() => { document.querySelectorAll('.shepherd-element, .shepherd-modal-overlay-container, "
                    "[class*=\"mention-wrapper\"]').forEach(e => e.remove()); }"
                )
                sms_prompt_logged = await self._handle_sms_prompt(page, sms_prompt_logged)

                publish_button = page.get_by_role("button", name="发布", exact=True)
                if await publish_button.count():
                    await publish_button.click(force=True)
                await page.wait_for_url(
                    "https://creator.douyin.com/creator-micro/content/manage**",
                    timeout=3000,
                )
                douyin_logger.success(_msg("🥳", "视频发布成功，小人开心收工"))
                await publish_capture.flush()
                return
            except Exception:
                await self.handle_auto_video_cover(page)
                douyin_logger.info(_msg("🏃", "小人正在冲刺发布视频"))
                if self.debug:
                    await page.screenshot(full_page=True)
                await asyncio.sleep(0.5)

    async def _handle_sms_prompt(self, page: Page, sms_prompt_logged: bool) -> bool:
        """检测并处理短信验证码弹窗，返回「是否已提示过等待验证码」。"""
        sms_input = page.locator(
            'input[placeholder*="验证码"], input[type="tel"], input[placeholder*="短信"], input[placeholder*="手机号"]'
        ).first
        if not (await sms_input.count() and await sms_input.is_visible()):
            return sms_prompt_logged

        douyin_logger.warning(_msg("📱", "检测到短信验证码弹窗"))
        # 点击「获取验证码」按钮（仅首次）
        get_code_btn = page.get_by_text("获取验证码").first
        if await get_code_btn.count() and await get_code_btn.is_visible():
            await get_code_btn.click()
            douyin_logger.info(_msg("📤", "已点击「获取验证码」，请查看手机短信"))
        code_file = os.path.join(BASE_DIR, "verify_code.txt")
        code = await _read_verify_code(code_file)
        if code:
            await self._submit_sms_verify_code(page, sms_input, code, code_file)
            return False
        if not sms_prompt_logged:
            douyin_logger.warning(_msg("⏳", f"等待验证码输入；可在交互终端直接输入，或写入文件: {code_file}"))
            return True
        return sms_prompt_logged

    async def douyin_upload_video(self):
        async with async_playwright() as playwright:
            await self.upload(playwright)

    async def main(self):
        await self.douyin_upload_video()

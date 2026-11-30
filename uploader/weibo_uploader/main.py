# -*- coding: utf-8 -*-
"""微博视频上传。

登录（扫码 / cookie 校验 / setup）在 login.py，共用常量与工具在 common.py；
这里保留上传类，并把登录入口重新导出，保持 `from uploader.weibo_uploader.main import ...` 可用。

发布页：点击首页「视频」入口弹出新窗口（视频发布页）
"""

from __future__ import annotations

import asyncio
import os
import re
import time
from pathlib import Path

from playwright.async_api import Page, Playwright, TimeoutError as PWTimeoutError, async_playwright

from conf import LOCAL_CHROME_HEADLESS, LOCAL_CHROME_PATH
from uploader.base_video import BaseVideoUploader
from uploader.weibo_uploader.collection import (
    _create_collection,
    _find_collection_panel,
    _open_collection_switch,
    _pick_existing_collection,
)
from uploader.weibo_uploader.common import (
    WEIBO_HOME_URL,
    _build_launch_kwargs,
    _msg,
    _resolve_account_file,
    weibo_logger,
)
from uploader.weibo_uploader.login import cookie_auth, weibo_cookie_gen, weibo_setup

__all__ = [
    "WeiBoVideo",
    "weibo_cookie_gen",
    "weibo_setup",
    "cookie_auth",
    "weibo_logger",
]


async def _is_cover_layer_closed(cover_layer) -> bool:
    try:
        return not await cover_layer.is_visible()
    except Exception:
        return True


async def _raise_cover_error(cover_layer) -> None:
    """识别层内的裁切/格式/上传失败文案并抛错。"""
    try:
        layer_txt = await cover_layer.inner_text()
    except Exception:
        layer_txt = ""
    for err in ("裁切失败", "上传失败", "图片格式", "封面上传失败", "重新上传", "格式不支持"):
        if err in layer_txt:
            raise RuntimeError(f"封面裁切/上传失败：{err}")


async def _click_finish_once(finish_btn) -> None:
    """点一次"完成"（明确 disabled 时跳过）。"""
    try:
        if await finish_btn.count() and await finish_btn.is_visible():
            if (await finish_btn.get_attribute("aria-disabled")) != "true":
                await finish_btn.click(timeout=3000)
    except Exception:
        pass


async def _publish_success_visible(again_btn, success_layer) -> bool:
    """成功判据：出现「再发一条视频」按钮，或隐藏成功层变可见。"""
    try:
        if await again_btn.is_visible():
            weibo_logger.success(_msg("🥳", "视频发布成功（出现「再发一条视频」）"))
            return True
    except Exception:
        pass
    try:
        if await success_layer.is_visible():
            weibo_logger.success(_msg("🥳", "视频发布成功（成功层可见）"))
            return True
    except Exception:
        pass
    return False


async def _confirm_publish_dialog(page: Page) -> None:
    """处理可能出现的二次确认对话框。"""
    try:
        dialog = page.locator('.woo-dialog-main, .woo-modal-wrap, [class*="Dialog"]').first
        if not (await dialog.count() and await dialog.is_visible()):
            return
        for name in ("确定", "确认", "继续", "仍然发布", "发布"):
            cb = dialog.locator(f'button:has(span:text-is("{name}"))').first
            if await cb.count() and await cb.is_visible():
                await cb.evaluate("el => el.click()")
                weibo_logger.info(_msg("🏃", f"已确认对话框：{name}"))
                return
    except Exception:
        pass


class WeiBoVideo(BaseVideoUploader):
    """微博视频上传。

    流程：打开首页 → 点「视频」入口弹出发布窗口 → 上传视频文件 →
         等待上传完成 → 填标题 → 上传封面 → 勾选二创 + AI声明 →
         填描述 → 点击发布。
    """

    def __init__(
        self,
        title,
        file_path,
        tags,
        account_file,
        publish_date=0,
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
        self.publish_date = publish_date
        self.desc = desc or ""
        self.thumbnail_path = thumbnail_path
        self.collection_name = collection_name
        self.debug = debug
        self.headless = headless
        self.local_executable_path = LOCAL_CHROME_PATH
        self.max_title_length = 30

    async def validate_upload_args(self):
        if not os.path.exists(self.account_file):
            raise RuntimeError(f"cookie文件不存在，请先完成微博登录: {self.account_file}")
        if not await cookie_auth(self.account_file):
            raise RuntimeError(f"cookie文件已失效，请先完成微博登录: {self.account_file}")
        if not self.title or not str(self.title).strip():
            raise ValueError("视频标题不能为空")
        if not self.thumbnail_path:
            raise ValueError("微博视频发布必须提供封面图（--thumbnail）")
        self.file_path = str(self.validate_video_file(self.file_path))
        self.thumbnail_path = str(self.validate_image_file(self.thumbnail_path))
        # 封面文件 < 5MB
        thumb_size = Path(self.thumbnail_path).stat().st_size
        if thumb_size > 5 * 1024 * 1024:
            raise ValueError(f"封面文件过大（{thumb_size / 1024 / 1024:.1f}MB），微博要求 < 5MB")

    async def upload(self, playwright: Playwright) -> None:
        weibo_logger.info(_msg("🧍", "先检查 cookie 和视频文件"))
        await self.validate_upload_args()
        weibo_logger.info(_msg("🥳", "上传前检查通过"))

        browser = await playwright.chromium.launch(**_build_launch_kwargs(headless=self.headless))
        context = await browser.new_context(
            storage_state=self.account_file,
            viewport={"width": 1280, "height": 2000},  # 高视口，确保发布按钮等在可视区
        )

        try:
            page = await context.new_page()
            await page.goto(WEIBO_HOME_URL, timeout=60000, wait_until="domcontentloaded")
            await page.wait_for_timeout(3000)
            weibo_logger.info(_msg("🏃", f"开始上传视频: {self.title}"))

            # 1) 点击首页「视频」入口，弹出发布窗口（popup）
            publish_page = await self._open_video_publish_page(page)

            # 2) 上传视频文件
            await self._upload_video_file(publish_page)

            # 3) 等待视频真正上传完成（"上传完成"块可见）
            await self._wait_upload_complete(publish_page)

            # 4) 类型 = 二创（必选）
            await self._select_type(publish_page)

            # 5) 内容声明 = 含AI生成内容（必选）
            await self._select_declaration(publish_page)

            # 6) 填写标题（必填）
            await self._fill_title(publish_page)

            # 7) 上传封面（必填）
            await self._upload_thumbnail(publish_page)

            # 8) 合集：选已有，没有则新建（配置了 collection_name 时）
            if self.collection_name:
                await self._apply_collection(publish_page)

            # 9) 填写描述（包含标签）
            await self._fill_description(publish_page)

            # 10) 点击发布并校验真成功
            await self._submit_publish(publish_page)

            # 保存 cookie
            await context.storage_state(path=self.account_file)
            weibo_logger.success(_msg("🥳", "cookie 更新完毕"))
        finally:
            await context.close()
            await browser.close()

    async def _open_video_publish_page(self, page: Page) -> Page:
        """点击首页「视频」入口，等待 popup 视频发布页。"""
        async with page.expect_popup(timeout=30000) as popup_info:
            # 录制脚本：page.locator("span").filter(has_text="视频").click()
            video_btn = page.locator("span").filter(has_text="视频").first
            await video_btn.wait_for(state="visible", timeout=15000)
            await video_btn.click()
        publish_page = await popup_info.value
        await publish_page.wait_for_timeout(3000)
        weibo_logger.info(_msg("🏃", "已打开视频发布页"))
        return publish_page

    async def _upload_video_file(self, page: Page) -> None:
        """点击「上传视频」按钮并设置文件。"""
        # 录制脚本：page2.get_by_role("button", name="上传视频").click()
        upload_btn = page.get_by_role("button", name="上传视频")
        await upload_btn.wait_for(state="visible", timeout=15000)

        # 通过 file chooser 设置文件
        async with page.expect_file_chooser(timeout=10000) as fc_info:
            await upload_btn.click()
        file_chooser = await fc_info.value
        await file_chooser.set_files(self.file_path)
        weibo_logger.info(_msg("🏃", f"已选择视频文件: {self.file_path}"))

    async def _wait_upload_complete(self, page: Page, timeout: int = 900) -> None:
        """等待视频真正上传完成。

        真实 DOM：上传区有三个并列的 `_info` 块（上传中 / 暂停中 / 上传完成），未到的
        状态用 `display:none` 隐藏，只有当前状态那块可见：
          - 上传中：`<span>上传中</span>` + `269.61MB/269.61MB`
          - 上传完成：`<i class="woo-font woo-font--check">` + `<span>上传完成</span>`
        以"上传完成"块**变为可见**作为唯一完成判据（三块文字都恒在 DOM 里，不能用文字存在与否判断）。
        """
        start = time.monotonic()
        done = page.locator('div:has(> i.woo-font--check) span:text-is("上传完成")').first
        uploading = page.locator('span:text-is("上传中")').first
        last_log = 0.0
        while True:
            if time.monotonic() - start > timeout:
                raise TimeoutError(f"视频上传超时（>{timeout}s）")

            body = ""
            try:
                body = await page.inner_text("body")
            except Exception:
                pass
            if "上传失败" in body:
                raise RuntimeError("视频上传失败")

            try:
                if await done.is_visible():
                    weibo_logger.success(_msg("🥳", "视频上传完毕（'上传完成' 可见）"))
                    return
            except Exception:
                pass

            if time.monotonic() - last_log > 5:
                try:
                    if await uploading.is_visible():
                        m = re.search(r"上传中[\s\S]{0,60}?([\d.]+)\s*MB\s*/\s*([\d.]+)\s*MB", body)
                        if m:
                            weibo_logger.info(_msg("🏃", f"上传中 {m.group(1)}/{m.group(2)}MB"))
                        else:
                            weibo_logger.info(_msg("🏃", "上传中…"))
                except Exception:
                    pass
                last_log = time.monotonic()
            await asyncio.sleep(2)

    async def _fill_title(self, page: Page) -> None:
        """填写标题（最长30字）。"""
        title_field = page.get_by_placeholder("填写标题（0～30个字）")
        await title_field.wait_for(state="visible", timeout=15000)
        title = self.title[: self.max_title_length]
        await title_field.click()
        await title_field.fill(title)
        weibo_logger.info(_msg("🏷️", f"标题已填写: {title}"))

    async def _upload_thumbnail(self, page: Page) -> None:
        """上传封面（必填）。

        真实 DOM/坑位：
          - 主表单 `<a>上传封面</a>` → 弹出「编辑封面」层 `_layer_1mhd8_153`（层内有
            `input[type=file]._file_1mhd8_65`，可直接 set_input_files）。
          - **关键坑**：选图后封面要走**服务端裁切**，期间层内显示"裁切处理中/处理中请稍后…"，
            "完成"按钮此时点了也不生效；而「编辑封面」层开着时，微博会把**主表单层
            `_layer_19x8d_246` 置为 display:none** → 之后的合集开关/发布按钮全部 0 尺寸点不动。
          - 因此必须：等裁切处理结束(cropper 出 blob 图且无"处理中"字样) → 点"完成" →
            **确认编辑封面层已关闭**（否则重试/抛错），主表单才会恢复可见。
        """
        cover_layer = await self._open_cover_layer(page)
        await self._set_cover_file(page)
        await self._wait_cover_crop_closed(page, cover_layer)
        await self._confirm_main_form_visible(page)
        weibo_logger.success(_msg("🖼️", "封面已上传并完成"))

    async def _open_cover_layer(self, page: Page):
        """打开「上传封面」并等到「编辑封面」层出现。"""
        upload_link = page.get_by_role("link", name="上传封面").first
        if not await upload_link.count():
            upload_link = page.locator('a:has-text("上传封面")').first
        await upload_link.wait_for(state="visible", timeout=20000)
        await upload_link.click()
        await page.wait_for_timeout(1200)

        cover_layer = page.locator('div.wbpro-layer:has(div:text-is("编辑封面"))').first
        await cover_layer.wait_for(state="visible", timeout=15000)
        return cover_layer

    async def _set_cover_file(self, page: Page) -> None:
        """塞封面文件并等 cropper 本地出图。

        用 .first 命中可见主输入；.last 会命中隐藏面板里 0 尺寸的裁切器，
        导致"裁切处理中"永久卡住、发不出 picupload 请求。
        """
        file_input = page.locator('input[type="file"][accept*="jpg"]').first
        await file_input.wait_for(state="attached", timeout=15000)
        await file_input.set_input_files(self.thumbnail_path)
        weibo_logger.info(_msg("🏃", f"已选择封面图片: {self.thumbnail_path}"))

        blob_img = page.locator('.cropper-container img[src^="blob:"], .wb_cropper img[src^="blob:"]').first
        try:
            await blob_img.wait_for(state="attached", timeout=20000)
        except PWTimeoutError:
            weibo_logger.warning(_msg("⚠️", "cropper 未见 blob 图，仍尝试点完成"))
        await page.wait_for_timeout(500)

    async def _wait_cover_crop_closed(self, page: Page, cover_layer) -> None:
        """周期性点"完成"，直到「编辑封面」层关闭；层内报错直接抛。

        裁切时长因图/网络而异，不赌固定时长、不赌某个请求，只认真实结果（层是否关闭）；
        裁切处理中点了无害，处理完的那次点击就会关闭层。
        """
        finish_btn = cover_layer.locator('div.wbpro-layer-btn button:has(span:text-is("完成"))').first
        if not await finish_btn.count():
            finish_btn = cover_layer.locator('button:has(span:text-is("完成"))').first
        last_click = 0.0
        start = time.monotonic()
        while time.monotonic() - start < 300:  # 宽松 5 分钟
            if await _is_cover_layer_closed(cover_layer):
                return
            await _raise_cover_error(cover_layer)
            if time.monotonic() - last_click > 4:
                await _click_finish_once(finish_btn)
                last_click = time.monotonic()
            await asyncio.sleep(2)
        raise RuntimeError("封面「完成」后编辑封面层长时间(>300s)未关闭，疑似裁切服务异常")

    async def _confirm_main_form_visible(self, page: Page) -> None:
        """确认主表单层已恢复可见（display 从 none 变回）。"""
        main_form = page.locator('div.wbpro-layer[class*="_layer_19x8d"]').first
        try:
            await main_form.wait_for(state="visible", timeout=10000)
        except PWTimeoutError:
            weibo_logger.warning(_msg("⚠️", "封面关闭后主表单未确认可见，继续尝试"))

    async def _select_type(self, page: Page) -> None:
        """类型（必选）：选择「二创」。

        真实 DOM：`<div class="_type_1vpmt_29">` 下两个
        `<label class="woo-radio-main"><input type=radio><span class="woo-radio-shadow"><span class="woo-radio-text">二创</span></label>`，
        选中后对应 `woo-radio-shadow` 追加 `woo-radio-checked`。
        """
        label = page.locator('label.woo-radio-main:has(span.woo-radio-text:text-is("二创"))').first
        await label.wait_for(state="visible", timeout=20000)
        await label.click()
        await page.wait_for_timeout(500)

        checked_sel = 'label.woo-radio-main:has(span.woo-radio-text:text-is("二创")) span.woo-radio-checked'
        if not await page.locator(checked_sel).count():
            # 兜底：直接勾选 radio input
            try:
                await label.locator('input.woo-radio-input').check()
                await page.wait_for_timeout(300)
            except Exception:
                pass
        if not await page.locator(checked_sel).count():
            raise RuntimeError("类型「二创」未选中")
        weibo_logger.info(_msg("🏷️", "类型已选：二创"))

    async def _select_declaration(self, page: Page) -> None:
        """内容声明（必选）：选择「含AI生成内容」。

        真实 DOM：
          - 触发下拉：`<div class="_gap1_nsgmr_26">` 内 `.woo-pop-ctrl`（带 caretDown 的 wbpro-select）
          - 弹层：`<div class="_panel_nsgmr_114">`，选项 `<button class="_option..."><span class="_optionLabel...">含AI生成内容</span></button>`
          - 选中后该 button 内 `._check_nsgmr_237` 追加 `_checkActive_nsgmr_251`（带 _checkMark）
          - 底部 `._footer_nsgmr_270 button`（"确定"）关闭弹层
        """
        # 打开下拉
        trigger = page.locator('div[class*="_gap1_nsgmr"] .woo-pop-ctrl').first
        if not await trigger.count():
            trigger = page.locator('div:has(> div[class*="_tit1_nsgmr"]) .woo-pop-ctrl').first
        await trigger.wait_for(state="visible", timeout=15000)
        await trigger.click()
        await page.wait_for_timeout(1000)

        panel = page.locator('div[class*="_panel_nsgmr"]').first
        if await panel.count():
            try:
                await panel.wait_for(state="visible", timeout=8000)
            except PWTimeoutError:
                panel = None
        else:
            panel = None

        scope = panel if panel is not None else page
        ai_opt = scope.locator('button:has(span:text-is("含AI生成内容"))').first
        await ai_opt.wait_for(state="visible", timeout=8000)
        await ai_opt.click()
        await page.wait_for_timeout(500)

        # 校验选中态
        if not await ai_opt.locator('[class*="_checkActive"]').count():
            weibo_logger.warning(_msg("⚠️", "内容声明「含AI生成内容」疑似未激活，仍尝试点确定"))

        # 点确定关闭弹层
        confirm = scope.locator('div[class*="_footer_nsgmr"] button:has(span:text-is("确定"))').first
        if not await confirm.count():
            confirm = scope.locator('button:has(span:text-is("确定"))').last
        if await confirm.count():
            await confirm.click()
            await page.wait_for_timeout(500)
        weibo_logger.info(_msg("🏷️", "内容声明已选：含AI生成内容"))

    async def _fill_description(self, page: Page) -> None:
        """填写描述区域（正文 + 标签）。

        微博描述区 placeholder: "有什么新鲜事想分享给大家？"
        标签用 #话题# 格式插入到描述末尾。
        """
        desc_field = page.get_by_placeholder("有什么新鲜事想分享给大家？")
        if not await desc_field.count():
            weibo_logger.warning(_msg("⚠️", "未找到描述输入框"))
            return

        # 组装描述内容：正文 + 标签
        content = self.desc
        if self.tags:
            tag_str = " ".join(f"#{t}#" for t in self.tags)
            content = f"{content}\n{tag_str}" if content else tag_str

        if content:
            await desc_field.click()
            await desc_field.fill(content)
            weibo_logger.info(_msg("📝", f"描述已填写（{len(content)}字）"))

    async def _apply_collection(self, page: Page) -> None:
        """合集：选已有，没有则新建。

        真实 DOM：打开「合集」开关后出现合集面板 `._scroll_19x8d_143`——已有合集每行一个
        `woo-checkbox` + 只读 `input value="名字(共N集)"`；末尾 `._add_19x8d_63`（「新建合集」）。
          - 已有：勾选名字匹配（去掉"(共N集)"后缀后）那一行的 checkbox。
          - 没有：点「新建合集」→ 新增一行(自动勾选)且带可编辑 input → 填合集名(≤12)。
        """
        target = (self.collection_name or "").strip()
        if not target:
            return
        await _open_collection_switch(page)
        panel = await _find_collection_panel(page)
        if panel is None:
            return
        if await _pick_existing_collection(page, panel, target):
            return
        await _create_collection(page, panel, target)

    async def _submit_publish(self, page: Page) -> None:
        """点击发布并校验真成功。

        真实 DOM：
          - 发布按钮：`._check_2z30i_81 button`（内容"发布"）。按钮中心可能被空 div 覆盖，
            用 JS 触发按钮自身 click 绕过遮罩。
          - 成功唯一可靠判据：隐藏成功层 `_layer1_9a8j7_2` 由 `display:none` 变**可见**，
            其中含"再发一条视频"按钮 → 用它/该按钮可见判定真成功。
            （"视频已上传成功，将在转码后发布"文字是恒存在的隐藏模板，不能作判据。）
          - 60s 内判不到成功 → 抛错（不再冒充成功），交由上层记失败。
        """
        # 关掉可能残留的下拉/弹层
        try:
            await page.keyboard.press("Escape")
            await page.wait_for_timeout(300)
        except Exception:
            pass

        publish_btn = page.locator('div[class*="_check_2z30i"] button:has(span:text-is("发布"))').first
        if not await publish_btn.count():
            publish_btn = page.get_by_role("button", name="发布").first
        await publish_btn.wait_for(state="visible", timeout=15000)
        await publish_btn.evaluate("el => el.click()")
        weibo_logger.info(_msg("🏃", "已点击发布按钮(JS)"))

        success_layer = page.locator('div[class*="_layer1_9a8j7"]').first
        again_btn = page.locator('button:has(span:text-is("再发一条视频"))').first
        start = time.monotonic()
        while time.monotonic() - start < 60:
            if await _publish_success_visible(again_btn, success_layer):
                return
            await _confirm_publish_dialog(page)
            await page.wait_for_timeout(1500)

        raise RuntimeError("发布后 60s 未见成功层/「再发一条视频」，判定发布未成功（未入库）")

    async def main(self):
        async with async_playwright() as playwright:
            await self.upload(playwright)

# -*- coding: utf-8 -*-
"""视频号上传基类：页面打开、文件选择、表单填写、合集/标注与发布按钮交互。"""

from __future__ import annotations

import asyncio
import os
import time

from datetime import datetime
from pathlib import Path

from patchright.async_api import Page

from conf import BASE_DIR, DEBUG_MODE, LOCAL_CHROME_HEADLESS, LOCAL_CHROME_PATH
from uploader.base_video import BaseVideoUploader
from uploader.tencent_uploader.common import (
    TENCENT_HOME_URL,
    TENCENT_PUBLISH_STRATEGY_IMMEDIATE,
    TENCENT_PUBLISH_STRATEGY_SCHEDULED,
    TENCENT_UPLOAD_URL,
    _msg,
    _resolve_account_file,
    format_str_for_short_title,
    tencent_logger,
)
from uploader.tencent_uploader.form import CollectionMixin
from uploader.tencent_uploader.login import cookie_auth

FILE_INPUT_POLL_TIMES = 60
PUBLISH_BUTTON_WAIT_TIMES = 60
PUBLISH_RESULT_WAIT_SECONDS = 10
UPLOAD_PROGRESS_REPORT_SECONDS = 30


async def _find_file_input(page: Page):
    """在主 frame 与所有 iframe 中查找文件上传框（视频号编辑器可能在 iframe 内）。"""
    for fr in page.frames:
        try:
            fi = fr.locator('input[type="file"]')
            if await fi.count():
                return fi.first
        except Exception:
            continue
    return None


async def _click_publish_entry(page: Page) -> bool:
    """点首页的「发表视频」按钮；点不到时返回 False（由调用方继续轮询）。"""
    try:
        publish_buttons = await page.get_by_role("button").all()
    except Exception:
        publish_buttons = []
    for candidate in publish_buttons:
        try:
            button_text = (await candidate.inner_text()).strip()
            is_visible = await candidate.is_visible()
        except Exception:
            continue
        if "发表视频" in button_text and is_visible:
            await candidate.click(force=True)
            return True
    return False


async def _save_no_file_input_debug(page: Page) -> None:
    """留下失败现场截图：没登录 / 落首页 / iframe 没加载完 / 平台改版，光看错误串分不出来。"""
    try:
        shot = Path(BASE_DIR) / "debug_tencent_no_file_input.png"
        await page.screenshot(path=str(shot), full_page=True)
        tencent_logger.info(
            _msg("📸", f"失败现场已截图 {shot}; url={page.url}; frames={[fr.url[:80] for fr in page.frames]}")
        )
    except Exception:
        pass


async def _publish_button_ready(page: Page) -> bool:
    """「发表」按钮存在且可用，说明视频已上传完成。"""
    publish_button = page.locator('div.form-btns button:has-text("发表"):visible').first
    if not await publish_button.count():
        return False
    button_class = await publish_button.get_attribute("class")
    if await publish_button.is_disabled():
        return False
    return not button_class or "weui-desktop-btn_disabled" not in button_class


class TencentBaseUploader(CollectionMixin, BaseVideoUploader):
    def __init__(
        self,
        publish_date: datetime | int,
        account_file,
        publish_strategy: str = TENCENT_PUBLISH_STRATEGY_IMMEDIATE,
        debug: bool = DEBUG_MODE,
        headless: bool = LOCAL_CHROME_HEADLESS,
        collection_name: str | None = None,
    ):
        self.publish_date = publish_date
        self.account_file = _resolve_account_file(account_file)
        self.publish_strategy = publish_strategy
        self.debug = debug
        self.headless = headless
        self.collection_name = collection_name
        self.local_executable_path = LOCAL_CHROME_PATH

    async def validate_base_args(self):
        if not os.path.exists(self.account_file):
            raise RuntimeError(f"cookie文件不存在，请先完成视频号登录: {self.account_file}")
        if not await cookie_auth(self.account_file):
            raise RuntimeError(f"cookie文件已失效，请先完成视频号登录: {self.account_file}")
        if self.publish_strategy not in {TENCENT_PUBLISH_STRATEGY_IMMEDIATE, TENCENT_PUBLISH_STRATEGY_SCHEDULED}:
            raise ValueError(f"不支持的发布策略: {self.publish_strategy}")

        if self.publish_strategy == TENCENT_PUBLISH_STRATEGY_SCHEDULED:
            self.publish_date = self.validate_publish_date(self.publish_date)
        else:
            self.publish_date = 0

    async def wait_for_realtime_verification(
        self,
        page: Page,
        qr_path: str | Path | None = None,
        timeout_seconds: float = 10 * 60,
        poll_interval_seconds: float = 2,
    ) -> Path | None:
        dialog = page.locator("div.weui-desktop-dialog__wrp:visible").filter(has_text="实名验证").first
        if not await dialog.count() or not await dialog.is_visible():
            return None

        output_path = (
            Path(qr_path)
            if qr_path
            else Path(self.account_file).with_name(f"{Path(self.account_file).stem}_verification_qr.png")
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        await dialog.screenshot(path=str(output_path))
        tencent_logger.warning(_msg("📱", f"需要管理员微信扫码完成实名验证: {output_path}"))

        deadline = asyncio.get_running_loop().time() + timeout_seconds
        while await dialog.count() and await dialog.is_visible():
            if asyncio.get_running_loop().time() >= deadline:
                raise TimeoutError("等待视频号管理员实名验证超时")
            await asyncio.sleep(poll_interval_seconds)

        tencent_logger.success(_msg("🥳", "管理员实名验证已完成，继续发表"))
        return output_path

    async def set_schedule_time_tencent(self, page: Page, publish_date: datetime):
        label_element = page.locator("label").filter(has_text="定时").nth(1)
        await label_element.click()
        await page.click('input[placeholder="请选择发表时间"]')

        current_month = publish_date.strftime("%m月")
        page_month = await page.inner_text('span.weui-desktop-picker__panel__label:has-text("月")')
        if page_month != current_month:
            await page.click("button.weui-desktop-btn__icon__right")

        elements = await page.query_selector_all("table.weui-desktop-picker__table a")
        for element in elements:
            if "weui-desktop-picker__disabled" in await element.evaluate("el => el.className"):
                continue
            text = await element.inner_text()
            if text.strip() == str(publish_date.day):
                await element.click()
                break

        await page.click('input[placeholder="请选择时间"]')
        await page.keyboard.press("Control+KeyA")
        await page.keyboard.type(publish_date.strftime("%H"))
        await page.keyboard.press("Enter")  # 确认小时并关闭时间下拉
        await page.wait_for_timeout(500)
        # 收起时间选择浮层：直接点描述区可能被 weui-desktop-dialog 遮挡，做容错
        try:
            await page.locator("div.input-editor").click(timeout=5000)
        except Exception:
            await page.keyboard.press("Escape")

    async def open_upload_page(self, page: Page) -> None:
        # 视频号已改版：直接全页加载 /platform/post/create 会被跳回 /platform 首页，
        # 发布表单 iframe 只加载空壳（Vue 不挂载），页面上没有任何 input[type=file]。
        # 正确入口：先进首页，再点可见的「发表视频」按钮做客户端跳转，表单才会真正挂载。
        await page.goto(TENCENT_HOME_URL, timeout=120000, wait_until="domcontentloaded")
        # cookie 失效时前端 JS 会跳转到登录页, 提前发现并报明确的错误
        try:
            await page.wait_for_url("**/login.html**", timeout=8000)
            raise RuntimeError("视频号 cookie 已失效（被跳转到登录页），请重新扫码登录后再发布")
        except TimeoutError:
            pass  # 8 秒内未跳转, 正常
        except RuntimeError:
            raise
        except Exception:
            pass
        if any("open.weixin.qq.com/connect/qrconnect" in fr.url for fr in page.frames):
            raise RuntimeError("视频号 cookie 已失效（被跳转到登录页），请重新扫码登录后再发布")
        try:
            await page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass
        # 注意：get_by_text("发表视频") 会命中一个隐藏的说明 <p>（不可点）；
        # 首页真正可点的入口是 button.weui-desktop-btn。
        publish_entry = page.locator("button.weui-desktop-btn", has_text="发表视频").first
        try:
            await publish_entry.wait_for(state="visible", timeout=30000)
            await publish_entry.click()
        except Exception:
            # 兜底：按钮没点到时退回老逻辑直接跳转（可能仍是空壳，但保持向后兼容）
            await page.goto(TENCENT_UPLOAD_URL, timeout=120000, wait_until="domcontentloaded")
        try:
            await page.wait_for_url("**/platform/post/create", timeout=120000)
        except Exception:
            pass

        # 上传表单在 micro/content/post/create 这个 iframe 里，domcontentloaded 时它还是空的。
        # 不等网络静默就去找 input[type=file]，会误报「未找到视频号文件上传框」——
        # 失败截图上左栏渲染正常、主内容区一片空白，看起来完全不像加载没完成。
        try:
            await page.wait_for_load_state("networkidle", timeout=30000)
        except Exception:
            pass  # 静默不了就算了，下面还有重试兜底

    async def upload_video_file(self, page: Page, file_path: str) -> None:
        fi = await _find_file_input(page)
        clicked_publish = False
        for _ in range(FILE_INPUT_POLL_TIMES):
            if fi is not None:
                break
            if not clicked_publish:
                # 新版视频号助手可能先落在首页，且「发表视频」按钮异步出现。
                clicked_publish = await _click_publish_entry(page)
            fi = await _find_file_input(page)
            if fi is None:
                await asyncio.sleep(1)
        if fi is None:
            await _save_no_file_input_debug(page)
            raise RuntimeError("未找到视频号文件上传框")
        await fi.set_input_files(file_path)

    async def set_short_title(self, page: Page, title: str, short_title: str | None = None) -> None:
        # 视频号「短标题」即界面上要求填写的“标题”（那个大编辑区其实是“视频描述”）。
        # 走 format_str_for_short_title 保证长度落在 7~15，避免发布时被校验拦下。
        value = format_str_for_short_title(short_title or title)
        # 优先用 placeholder 定位（已 dump 验证更稳），兜底旧的“短标题”相邻 input。
        field = page.locator('input[placeholder="填写短标题有机会获得更多流量"]').first
        if not await field.count():
            field = (
                page.get_by_text("短标题", exact=True)
                .locator("..")
                .locator("xpath=following-sibling::div")
                .locator('span input[type="text"]')
            )
        if await field.count():
            await field.fill(value)
            tencent_logger.info(_msg("🏷️", f"短标题已填写（{len(value)}字）：{value}"))
        else:
            tencent_logger.info(_msg("🧾", "未找到短标题输入框，跳过短标题"))

    async def _dismiss_switch_account_dialog(self, page: Page) -> None:
        # 视频号上传后偶发弹出「切换视频号」对话框(.changeAccount-dialog / .common-dialog)遮挡发布表单。
        # 它带「取消」按钮、非强制，点「取消」/ 右上角 × / Esc 跳过即可，用当前账号继续发布。
        cancel = page.locator('.changeAccount-dialog button:has-text("取消")').first
        closeb = page.locator('.changeAccount-dialog .weui-desktop-dialog__close-btn').first
        for cand in (cancel, closeb):
            try:
                if await cand.count() and await cand.is_visible():
                    await cand.click(timeout=2000)
                    await page.wait_for_timeout(600)
                    return
            except Exception:
                continue
        try:
            await page.keyboard.press("Escape")
            await page.wait_for_timeout(600)
        except Exception:
            pass

    async def fill_title_and_tags(self, page: Page) -> None:
        # 上传后偶发「切换视频号」弹窗遮挡描述框，点不动就关弹窗重试（以能点中描述框为成功标志）。
        for _ in range(4):
            try:
                await page.locator("div.input-editor").click(timeout=5000)
                break
            except Exception:
                await self._dismiss_switch_account_dialog(page)
                await page.wait_for_timeout(500)
        else:
            await page.locator("div.input-editor").click(timeout=8000)
        await page.keyboard.type(self.title)
        await page.keyboard.press("Enter")
        for tag in self.tags:
            await page.keyboard.type("#" + tag)
            await page.keyboard.press("Space")
        tencent_logger.info(_msg("🏷️", f"成功添加 hashtag: {len(self.tags)}"))

    async def fill_description(self, page: Page) -> None:
        await page.keyboard.press("Enter")
        await page.keyboard.type(self.desc)
        tencent_logger.info(_msg("🏷️", f"成功添加 desc: {len(self.desc)}"))

    async def _raise_upload_timeout(self, page: Page, timeout_seconds: int) -> None:
        try:
            shot = Path(BASE_DIR) / "debug_tencent_upload_timeout.png"
            await page.screenshot(path=str(shot), full_page=True)
            tencent_logger.error(_msg("📸", f"上传超时现场已截图 {shot}"))
        except Exception:
            pass
        raise RuntimeError(f"视频号上传超过 {timeout_seconds} 秒仍未完成（「发表」按钮一直不可用）")

    async def _retry_failed_upload(self, page: Page, retries: int, max_retries: int) -> None:
        """发现上传报错时删掉重传；重试用尽则带现场截图报错。"""
        if retries <= max_retries:
            tencent_logger.error(_msg("😵", f"发现上传出错了，准备重试（第 {retries}/{max_retries} 次）"))
            await self.handle_upload_error(page)
            return
        try:
            shot = Path(BASE_DIR) / "debug_tencent_upload_failed.png"
            await page.screenshot(path=str(shot), full_page=True)
            tencent_logger.error(_msg("📸", f"上传反复失败，现场已截图 {shot}"))
        except Exception:
            pass
        raise RuntimeError(
            f"视频号上传连续失败 {max_retries} 次，已停止重试"
            "（常见原因：文件过大、上行带宽太慢导致平台侧超时，或走了代理/VPN）"
        )

    async def wait_for_upload_complete(self, page: Page, timeout_seconds: int = 3600, max_retries: int = 3) -> None:
        """等上传完成。

        **必须有个头，而且重试必须有上限。** 原来是没有出口的 while True：上传出错就
        删掉重传，失败再删再传，永远循环；中间每 2 秒打一行「正在上传视频中...」——
        这条日志和真的在传一模一样，从外面完全分不出。

        实测（2026-08-11，172MB / 上行 ~0.5Mbps）：每次传到 4 分钟左右报错，然后重来，
        整整循环了近 2 小时也不会停，进程也不会退。用户看到的只有「正在上传视频中」，
        真相是同一段视频被反复上传了 20 多次。

        默认 1 小时 / 3 次重试：慢网络上大文件确实会传很久，上限要给够；
        但到点、或者重试用完，就带现场截图明确报错，不要静默地转下去。
        """
        deadline = time.monotonic() + timeout_seconds
        last_report = 0.0
        retries = 0
        while True:
            if time.monotonic() > deadline:
                await self._raise_upload_timeout(page, timeout_seconds)
            try:
                if await _publish_button_ready(page):
                    tencent_logger.info(_msg("🥳", "视频上传完毕"))
                    return

                # 每 2 秒刷一行同样的话没有信息量，只是把日志冲爆（实测 50 分钟刷了 1600 行）。
                # 30 秒一行，并且带上已等多久——「还要多久」是这里唯一有用的信息。
                now = time.monotonic()
                if now - last_report >= UPLOAD_PROGRESS_REPORT_SECONDS:
                    waited = int(timeout_seconds - (deadline - now))
                    tencent_logger.info(_msg("🏃", f"正在上传视频中...（已等 {waited} 秒）"))
                    last_report = now
                await asyncio.sleep(2)

                upload_failed = await page.locator("div.status-msg.error").count()
                delete_button = await page.locator('div.media-status-content div.tag-inner:has-text("删除")').count()
                if upload_failed and delete_button:
                    retries += 1
                    await self._retry_failed_upload(page, retries, max_retries)
            except RuntimeError:
                raise
            except Exception:
                await asyncio.sleep(2)

    async def _wait_publish_button(self, page: Page, is_draft: bool):
        """等发表/草稿按钮可见，期间持续清理遮罩弹窗。"""
        for _ in range(PUBLISH_BUTTON_WAIT_TIMES):
            await self._dismiss_switch_account_dialog(page)
            try:
                await page.evaluate(
                    """() => document.querySelectorAll('.mask, .changeAccount-dialog, .common-dialog').forEach(e => e.remove())"""
                )
            except Exception:
                pass
            publish_btn = (
                page.get_by_role("button", name="发表", exact=True).first
                if not is_draft
                else page.get_by_role("button", name="保存草稿").first
            )
            try:
                if await publish_btn.count() and await publish_btn.is_visible():
                    return publish_btn
            except Exception:
                pass
            await asyncio.sleep(1)
        tencent_logger.warning(_msg("😵", "60s 内未找到可见的发表/草稿按钮，尝试强制继续"))
        return publish_btn

    async def _click_publish_button(self, publish_btn) -> None:
        if not await publish_btn.count():
            return
        try:
            await publish_btn.click(timeout=4000)
        except Exception:
            await publish_btn.evaluate("el => el.click()")

    async def _await_publish_result(self, page: Page, publish_btn, is_draft: bool) -> bool:
        """判断发表/草稿是否已完成（成功返回 True）。"""
        if is_draft:
            await page.wait_for_url("**/post/list**", timeout=5000)
            tencent_logger.success(_msg("🥳", "视频草稿保存成功"))
            return True
        # 发表成功后视频号可能跳 /platform（首页）、/post/list 或留在 create 页但按钮消失。
        # 综合判断：URL 离开 /post/create 或 发表按钮不再存在。
        for _ in range(PUBLISH_RESULT_WAIT_SECONDS):
            await asyncio.sleep(1)
            if "/post/create" not in page.url:
                tencent_logger.success(_msg("🥳", "视频发布成功"))
                return True
            if not await publish_btn.count():
                tencent_logger.success(_msg("🥳", "视频发布成功（按钮已消失）"))
                return True
        raise Exception("发表后 10s 页面未变化")

    async def submit_publish(self, page: Page) -> None:
        is_draft = getattr(self, "is_draft", False)
        # 先等待并清理遮罩/弹窗,再等发表按钮出现
        publish_btn = await self._wait_publish_button(page, is_draft)
        # 点发表/草稿
        for attempt in range(20):
            try:
                await self._click_publish_button(publish_btn)
                await self._await_publish_result(page, publish_btn, is_draft)
                return
            except Exception as exc:
                current_url = page.url
                if is_draft and ("post/list" in current_url or "draft" in current_url):
                    tencent_logger.success(_msg("🥳", "视频草稿保存成功"))
                    return
                if (not is_draft) and "/post/create" not in current_url:
                    tencent_logger.success(_msg("🥳", "视频发布成功"))
                    return
                if attempt and attempt % 5 == 0:
                    tencent_logger.warning(_msg("😵", f"发布仍未完成(第{attempt}次)，异常: {str(exc)[:60]}"))
                tencent_logger.info(_msg("🏃", "视频正在发布中..."))
                await asyncio.sleep(1)
        raise RuntimeError("发布未在预期时间内完成，请检查发布页面")

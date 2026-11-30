# -*- coding: utf-8 -*-
"""抖音视频封面设置：打开封面弹窗、塞图、等「完成」解禁并关掉弹窗。"""

from __future__ import annotations

from patchright.async_api import Page

from uploader.douyin_uploader.common import _msg, _native_click, douyin_logger

COVER_MODAL_SELECTOR = "div.dy-creator-content-modal"


def _finish_button(cover_locator):
    return cover_locator.get_by_role("button", name="完成", exact=True).first


async def _confirm_cover_dialog(page: Page) -> None:
    """点"完成"后抖音可能弹二次确认（如未设横封面时问"确定完成？"）→ 点确认类按钮。"""
    for cname in ["确定", "确认", "仍然完成", "仍要完成", "继续"]:
        confirm = page.locator(".semi-modal-content").get_by_role("button", name=cname, exact=True).first
        if await confirm.count() and await confirm.is_visible():
            await _native_click(page, confirm)
            await page.wait_for_timeout(1500)
            return


class ThumbnailMixin:
    """视频封面上传（供 DouYinVideo 混入）。"""

    async def set_thumbnail(self, page: Page):
        if not self.thumbnail_landscape_path and not self.thumbnail_portrait_path:
            return

        douyin_logger.info(_msg("🏃", "小人正在设置视频封面"))
        # 先清掉 shepherd 新手引导浮层，否则它会拦截封面点击导致弹窗打不开
        await page.evaluate(
            "() => document.querySelectorAll('.shepherd-element,.shepherd-modal-overlay-container').forEach(e=>e.remove())"
        )

        cover_locator = await self._open_cover_dialog(page)
        if cover_locator is None:
            return
        await self._upload_cover_file(page, cover_locator)
        await self._wait_finish_enabled(page, cover_locator)
        if await self._click_finish_until_closed(page, cover_locator):
            douyin_logger.info(_msg("🥳", "视频封面设置完成，弹窗已关闭"))
        else:
            douyin_logger.warning(_msg("⚠️", "封面弹窗未能关闭，可能挡住自主声明/发布"))

    async def _open_cover_dialog(self, page: Page):
        """打开封面弹窗：抖音组件对普通/force click 常静默无效，统一用 _native_click
        派发完整原生事件序列；点后校验弹窗是否出现，没出现就重试。打不开返回 None。"""
        cover_area = page.locator('[class*="cover-"]').filter(has=page.locator("img")).first
        if not await cover_area.count():
            cover_area = page.locator('[class*="cover"]').first
        # 刚上传完页面还在过渡，先等封面区渲染稳定，去掉"页面没稳就点空"这个诱因
        try:
            await cover_area.wait_for(state="visible", timeout=8000)
        except Exception:
            pass
        await page.wait_for_timeout(1500)

        for attempt in range(5):
            trigger, trigger_txt = await self._find_cover_trigger(page, cover_area)
            await _native_click(page, trigger)
            douyin_logger.info(_msg("🖼️", f"已点「{trigger_txt}」尝试打开封面弹窗(第{attempt + 1}次)"))
            try:
                await page.wait_for_selector(COVER_MODAL_SELECTOR, timeout=5000)
                return page.locator(COVER_MODAL_SELECTOR).first
            except Exception:
                continue

        douyin_logger.warning(_msg("⚠️", "封面弹窗打不开，跳过自定义封面继续发布（交给推荐封面兜底）"))
        return None

    @staticmethod
    async def _find_cover_trigger(page: Page, cover_area):
        """hover 等「编辑封面/选择封面」入口浮现，返回 (元素, 文案)；都没等到就退回封面区。"""
        for _ in range(3):
            try:
                await cover_area.hover(force=True)
                await page.wait_for_timeout(600)
            except Exception:
                pass
            for txt in ["编辑封面", "选择封面", "设置封面"]:
                t = page.get_by_text(txt, exact=True).first
                if await t.count() and await t.is_visible():
                    return t, txt
        return cover_area, "封面区域"

    async def _upload_cover_file(self, page: Page, cover_locator) -> None:
        """把封面塞进「上传封面」的 input，而不是左侧 AI 参考图槽。

        弹窗内有两个 input.semi-upload-hidden-input（各自还带一个 -replace 兄弟）：
          ① 左侧「生成参考图」(AI封面参考图)——drag 区是 semi-upload-drag-area-custom，只有个 + 图标；
          ② 帧选择区「上传封面」——drag 区含 .semi-upload-drag-area-main-text「点击上传文件或拖拽…」。
        旧代码用 .first 取到了①，封面被塞进 AI 参考图槽→真封面没设上、检测/AI生成一直转，
        「完成」永远关不掉弹窗→挡住发布→超时（用户 F12 实测的真根因）。
        改为按 main-text 拖拽区精确定位②的上传 input，取不到再 .last 兜底。
        """
        await page.wait_for_timeout(1500)
        cover_upload = cover_locator.locator(
            '.semi-upload:has(.semi-upload-drag-area-main-text) input.semi-upload-hidden-input'
        ).first
        if await cover_upload.count() == 0:
            cover_upload = cover_locator.locator("input.semi-upload-hidden-input").last

        if self.thumbnail_portrait_path:
            # 弹窗默认就在“设置竖封面”页；防御性点一下 tab（已激活则忽略）
            try:
                await cover_locator.get_by_text("设置竖封面", exact=True).first.click(timeout=3000)
                await page.wait_for_timeout(800)
            except Exception:
                pass
            await cover_upload.set_input_files(self.thumbnail_portrait_path)
            await page.wait_for_timeout(3000)
            douyin_logger.info(_msg("🖼️", "竖版封面已上传到预览"))
        elif self.thumbnail_landscape_path:
            try:
                await cover_locator.get_by_text("设置横封面", exact=True).first.click(timeout=3000)
                await page.wait_for_timeout(800)
            except Exception:
                pass
            await cover_upload.set_input_files(self.thumbnail_landscape_path)
            await page.wait_for_timeout(3000)
            douyin_logger.info(_msg("🖼️", "横版封面已上传到预览"))

    @staticmethod
    async def _wait_finish_enabled(page: Page, cover_locator) -> None:
        """等「完成」按钮解禁：封面图处理完成前它是 semi-button-disabled，点了无效。"""
        for _ in range(30):  # 最多 ~15s 等图片处理、按钮解禁
            try:
                btn = _finish_button(cover_locator)
                if await btn.count():
                    cls = await btn.get_attribute("class") or ""
                    if "semi-button-disabled" not in cls:
                        return
            except Exception:
                pass
            await page.wait_for_timeout(500)

    async def _click_finish_until_closed(self, page: Page, cover_locator) -> bool:
        """点「完成」并验证弹窗真正 detach，返回是否关掉。

        抖音自定义组件普通 click 可能不抛异常也不生效，所以每轮点后都校验弹窗是否消失：
        消失才算成功；否则升级 _native_click、处理可能的二次确认、最后 Esc 兜底。
        """
        for attempt in range(4):
            if await self._click_finish_once(page, cover_locator):
                return True
            douyin_logger.debug(_msg("🖼️", f"封面「完成」后弹窗未关，重试(第{attempt + 1}次)"))
            await page.keyboard.press("Escape")
            await page.wait_for_timeout(1000)
            if await cover_locator.count() == 0:
                return True
        return False

    async def _click_finish_once(self, page: Page, cover_locator) -> bool:
        """点一次「完成」（不行就升级原生点击、再处理二次确认），返回弹窗是否已消失。"""
        btn = _finish_button(cover_locator)
        if not await btn.count():
            btn = cover_locator.locator("button.semi-button").filter(has_text="完成").first
        if await btn.count() and await btn.is_visible():
            try:
                await btn.click(timeout=4000)
            except Exception:
                pass
            await page.wait_for_timeout(1500)
            if await cover_locator.count() == 0:
                return True
            # 普通点没关掉 → 派发完整原生事件序列
            await _native_click(page, btn)
            await page.wait_for_timeout(1500)
            if await cover_locator.count() == 0:
                return True
        await _confirm_cover_dialog(page)
        return await cover_locator.count() == 0

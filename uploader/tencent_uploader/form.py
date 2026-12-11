# -*- coding: utf-8 -*-
"""视频号发布表单里的合集归集。"""

from __future__ import annotations

from patchright.async_api import Page

from uploader.tencent_uploader.common import _msg, tencent_logger


def _find_collection_option(page: Page, dropdown, collection_name: str):
    """在合集下拉里按名字精确匹配选项。"""
    return dropdown.locator(".option-list-wrap .option-item").filter(
        has=page.locator(f'.name:text-is("{collection_name}")')
    )


async def _click_collection_option(page: Page, option) -> None:
    """点合集选项：headless 下常被判不可见，滚动 → 普通点 → force → 派发原生 click 逐级兜底。"""
    target = option.first
    try:
        await target.scroll_into_view_if_needed(timeout=3000)
    except Exception:
        pass
    try:
        await target.click(timeout=4000)
    except Exception:
        try:
            await target.click(force=True, timeout=4000)
        except Exception:
            await target.dispatch_event("click")
    await page.wait_for_timeout(500)


class CollectionMixin:
    """合集归集：可留空，失败只告警、不阻断主发布流程。"""

    collection_name: str | None

    async def apply_collection(self, page: Page) -> None:
        """在发布表单页"添加到合集"下拉框按合集名精确选中（页面结构：option-item > .item > .name/.desc）。

        找不到匹配名字的合集时不展开/不选（保持未选状态直接发布，界面允许留空，
        不阻断主发布流程）。旧实现是"下拉项数>1就选第一项"，等价于随机选，已改为精确匹配。
        """
        if not self.collection_name:
            return
        try:
            trigger = page.get_by_text("添加到合集").first
            if await trigger.count() == 0:
                tencent_logger.info(_msg("🧾", "当前页面未发现「添加到合集」入口，跳过归集"))
                return
            dropdown = trigger.locator("xpath=following-sibling::div").first
            await dropdown.click(timeout=8000)
            await page.wait_for_timeout(800)

            option = _find_collection_option(page, dropdown, self.collection_name)
            if await option.count() == 0:
                tencent_logger.warning(
                    _msg("😵", f"合集下拉框未找到「{self.collection_name}」，跳过归集，保持未选状态")
                )
                await page.keyboard.press("Escape")
                await page.wait_for_timeout(300)
                return

            # headless 下 option 常报 "element is not visible"：下拉列表开在视口外/
            # 在 .option-list-wrap 滚动容器内，headful（大窗口）时在视野里能直接点中，
            # headless 默认视口小就点不中。逐级兜底见 _click_collection_option。
            await _click_collection_option(page, option)
            tencent_logger.success(_msg("🥳", f"已选择合集：{self.collection_name}"))
        except Exception as exc:
            tencent_logger.warning(_msg("😵", f"选择合集失败，跳过归集继续发布: {exc}"))
            try:
                await page.keyboard.press("Escape")
            except Exception:
                pass

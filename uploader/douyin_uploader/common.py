# -*- coding: utf-8 -*-
"""抖音上传与登录共用的常量、日志与页面小工具。"""

from __future__ import annotations

import asyncio
import os
import sys

from conf import get_browser_options
from utils.log import douyin_logger

# 同平台的 login/main 等模块仍从这里取这些辅助，保持转出
from uploader.shared import (  # noqa: F401
    build_login_result as _build_login_result,
    close_quietly as _close_quietly,
    emit_qrcode_callback as _emit_qrcode_callback,
    message as _msg,
)


__all__ = [
    "DOUYIN_PUBLISH_STRATEGY_IMMEDIATE",
    "DOUYIN_PUBLISH_STRATEGY_SCHEDULED",
    "douyin_logger",
]

DOUYIN_PUBLISH_STRATEGY_IMMEDIATE = "immediate"
DOUYIN_PUBLISH_STRATEGY_SCHEDULED = "scheduled"


def _launch_options(headless: bool | None = None, extra_args: list[str] | None = None) -> dict:
    """统一使用本地 Chrome 启动，避免依赖未安装的 Playwright 内置 Chromium。"""
    options = get_browser_options()
    if headless is not None:
        options["headless"] = headless
    if extra_args:
        options["args"] = [*options.get("args", []), *extra_args]
    return options


async def _read_verify_code(code_file: str) -> str:
    if os.path.exists(code_file):
        with open(code_file, encoding="utf-8") as file_obj:
            return file_obj.read().strip()

    if not sys.stdin or not sys.stdin.isatty():
        return ""

    try:
        return (await asyncio.to_thread(input, "请输入抖音短信验证码（直接回车可稍后重试）: ")).strip()
    except (EOFError, OSError):
        return ""


async def _native_click(page, locator) -> bool:
    """对元素做"真人级"点击：真实鼠标点中心 + 派发完整 pointer/mouse 事件序列。
    抖音身份验证组件（uc_verification_component）只认这整套事件，不认单纯 click。
    返回是否点击成功。"""
    try:
        await locator.scroll_into_view_if_needed(timeout=5000)
    except Exception:
        pass
    try:
        box = await locator.bounding_box()
    except Exception:
        box = None
    if not box:
        try:
            await locator.click(timeout=8000)
            return True
        except Exception:
            return False
    x = box["x"] + box["width"] / 2
    y = box["y"] + box["height"] / 2
    try:
        await page.mouse.move(x, y)
        await asyncio.sleep(0.15)
        await page.mouse.click(x, y)
        await asyncio.sleep(0.2)
        await page.evaluate(
            """({x, y}) => {
                const el = document.elementFromPoint(x, y);
                if (!el) return;
                const opts = {bubbles:true,cancelable:true,composed:true,clientX:x,clientY:y,view:window,pointerId:1,pointerType:'mouse',isPrimary:true,button:0,buttons:1};
                for (const t of ['pointerover','pointerenter','pointerdown','mousedown','pointerup','mouseup','click']) {
                    const C = t.startsWith('pointer') ? PointerEvent : MouseEvent;
                    try { el.dispatchEvent(new C(t, opts)); } catch(e){ try{ el.dispatchEvent(new MouseEvent(t,opts)); }catch(_){} }
                }
            }""",
            {"x": x, "y": y},
        )
        return True
    except Exception:
        return False



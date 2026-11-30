# -*- coding: utf-8 -*-
"""各平台 uploader 共用的登录辅助：文案、结果结构、二维码回调与启动参数。

这些函数原先在每个平台包里各抄一份、实现完全一致；集中到这里之后，新增平台
只需要写自己的差异部分（页面地址、选择器、cookie 子目录）。
"""

from __future__ import annotations

import inspect
from pathlib import Path

from conf import BASE_DIR, LOCAL_CHROME_PATH


def message(emoji: str, text: str) -> str:
    return f"{emoji} {text}"


def build_login_result(success, status, message, account_file, qrcode=None, current_url="") -> dict:
    """登录结果统一结构；不产出二维码的平台不传 qrcode 即可。"""
    return {
        "success": success,
        "status": status,
        "message": message,
        "account_file": str(account_file),
        "qrcode": qrcode,
        "current_url": current_url,
    }


def build_simple_login_result(success, status, message, account_file, current_url="") -> dict:
    """不产出二维码的平台（虎扑/YouTube）用的结果结构，保持原字段不变。"""
    return {
        "success": success,
        "status": status,
        "message": message,
        "account_file": str(account_file),
        "current_url": current_url,
    }


async def emit_qrcode_callback(callback, payload: dict) -> None:
    """二维码回调可能是普通函数，也可能是协程函数。"""
    if not callback:
        return
    result = callback(payload)
    if inspect.isawaitable(result):
        await result


def build_launch_kwargs(headless: bool) -> dict:
    kwargs = {"headless": headless}
    if LOCAL_CHROME_PATH:
        kwargs["executable_path"] = LOCAL_CHROME_PATH
    return kwargs


async def close_quietly(resource) -> None:
    """关闭浏览器/上下文；close 自身报错不能盖掉真正的业务异常。"""
    try:
        await resource.close()
    except Exception:
        pass


def account_file_resolver(platform_dir: str = ""):
    """相对文件名按 cookies/<platform_dir>/ 解析；带目录的相对路径按当前工作目录解析。"""

    def resolve(account_file: str | Path) -> str:
        path = Path(account_file).expanduser()
        if path.is_absolute():
            return str(path)
        if len(path.parts) == 1:
            base = Path(BASE_DIR) / "cookies"
            if platform_dir:
                base = base / platform_dir
            return str((base / path).resolve())
        return str(path.resolve())

    return resolve

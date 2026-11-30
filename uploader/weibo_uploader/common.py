# -*- coding: utf-8 -*-
"""微博上传与登录共用的常量、日志与工具函数。"""

from __future__ import annotations

import inspect
from pathlib import Path

from conf import BASE_DIR, LOCAL_CHROME_PATH
from utils.log import weibo_logger

WEIBO_HOME_URL = "https://weibo.com/"
WEIBO_LOGIN_URL = "https://weibo.com/newlogin?tabtype=weibo&gid=102803&openLoginLayer=0&url=https://weibo.com/"
WEIBO_PASSPORT_QR_URL = (
    "https://passport.weibo.com/sso/signin?entry=miniblog&source=miniblog&url=https%3A%2F%2Fweibo.com%2F"
)

QR_SELECTOR = 'img[src*="qrcode"], img[src*="qr"]'

__all__ = [
    "WEIBO_HOME_URL",
    "WEIBO_LOGIN_URL",
    "WEIBO_PASSPORT_QR_URL",
    "QR_SELECTOR",
    "weibo_logger",
]


def _msg(emoji: str, text: str) -> str:
    return f"{emoji} {text}"


def _build_login_result(
    success: bool,
    status: str,
    message: str,
    account_file: str,
    qrcode: dict | None = None,
    current_url: str = "",
) -> dict:
    return {
        "success": success,
        "status": status,
        "message": message,
        "account_file": str(account_file),
        "qrcode": qrcode,
        "current_url": current_url,
    }


async def _emit_qrcode_callback(qrcode_callback, payload: dict):
    if not qrcode_callback:
        return
    callback_result = qrcode_callback(payload)
    if inspect.isawaitable(callback_result):
        await callback_result


def _build_launch_kwargs(headless: bool) -> dict:
    launch_kwargs = {"headless": headless}
    if LOCAL_CHROME_PATH:
        launch_kwargs["executable_path"] = LOCAL_CHROME_PATH
    return launch_kwargs


def _resolve_account_file(account_file: str | Path) -> str:
    path = Path(account_file).expanduser()
    if path.is_absolute():
        return str(path)
    if len(path.parts) == 1:
        return str((Path(BASE_DIR) / "cookies" / "weibo_uploader" / path).resolve())
    return str(path.resolve())

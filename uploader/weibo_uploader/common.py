# -*- coding: utf-8 -*-
"""微博上传与登录共用的常量、日志与工具函数。"""

from __future__ import annotations

from pathlib import Path

from conf import BASE_DIR
from utils.log import weibo_logger
# 同平台的 login/main 等模块仍从这里取这些辅助，保持转出
from uploader.shared import (  # noqa: F401
    account_file_resolver,
    build_launch_kwargs as _build_launch_kwargs,
    build_login_result as _build_login_result,
    emit_qrcode_callback as _emit_qrcode_callback,
    message as _msg,
)

_resolve_account_file = account_file_resolver('weibo_uploader')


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


def _resolve_account_file(account_file: str | Path) -> str:
    path = Path(account_file).expanduser()
    if path.is_absolute():
        return str(path)
    if len(path.parts) == 1:
        return str((Path(BASE_DIR) / "cookies" / "weibo_uploader" / path).resolve())
    return str(path.resolve())

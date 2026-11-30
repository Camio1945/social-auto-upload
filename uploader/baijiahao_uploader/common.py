# -*- coding: utf-8 -*-
"""百家号上传与登录共用的常量、日志与工具函数。"""

from __future__ import annotations

from pathlib import Path

from conf import BASE_DIR
from utils.log import baijiahao_logger
# 同平台的 login/main 等模块仍从这里取这些辅助，保持转出
from uploader.shared import (  # noqa: F401
    account_file_resolver,
    build_launch_kwargs as _build_launch_kwargs,
    build_login_result as _build_login_result,
    emit_qrcode_callback as _emit_qrcode_callback,
    message as _msg,
)

_resolve_account_file = account_file_resolver('baijiahao_uploader')


# 模块内定义的公共名字（baijiahao_logger 由这里统一转出给 uploader / login 使用）
__all__ = [
    "BAIJIAHAO_LOGIN_URL",
    "BAIJIAHAO_HOME_URL",
    "BAIJIAHAO_PUBLISH_URL",
    "BAIJIAHAO_SUCCESS_URL_PREFIX",
    "QR_SELECTOR",
    "baijiahao_logger",
]

BAIJIAHAO_LOGIN_URL = "https://baijiahao.baidu.com/builder/theme/bjh/login"
BAIJIAHAO_HOME_URL = "https://baijiahao.baidu.com/builder/rc/home"
BAIJIAHAO_PUBLISH_URL = "https://baijiahao.baidu.com/builder/rc/edit?type=videoV2"
# 发布成功后跳转到的 URL 前缀
BAIJIAHAO_SUCCESS_URL_PREFIX = "https://baijiahao.baidu.com/builder/rc/clue"

# 百度 passport 二维码图片选择器
QR_SELECTOR = 'img[src^="https://passport.baidu.com/v2/api/qrcode"]'


def _resolve_account_file(account_file: str | Path) -> str:
    path = Path(account_file).expanduser()
    if path.is_absolute():
        return str(path)
    if len(path.parts) == 1:
        return str((Path(BASE_DIR) / "cookies" / "baijiahao_uploader" / path).resolve())
    return str(path.resolve())

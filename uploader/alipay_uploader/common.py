# -*- coding: utf-8 -*-
"""支付宝生活号上传与登录共用的常量、日志与工具函数。"""

from __future__ import annotations

from pathlib import Path

from conf import BASE_DIR
from utils.log import alipay_logger
# 同平台的 login/main 等模块仍从这里取这些辅助，保持转出
from uploader.shared import (  # noqa: F401
    account_file_resolver,
    build_launch_kwargs as _build_launch_kwargs,
    build_login_result as _build_login_result,
    emit_qrcode_callback as _emit_qrcode_callback,
    message as _msg,
)

_resolve_account_file = account_file_resolver('alipay_uploader')


ALIPAY_HOME_URL = "https://c.alipay.com/"
ALIPAY_PORTAL_HOME = "https://c.alipay.com/page/portal/home"
# 内容创作平台入口：必须带 _appScene=CONTENT&appId=xxx，否则会跳到生活号开通页 signup
ALIPAY_LIFE_ACCOUNT_URL = "https://c.alipay.com/page/life-account/index?_appScene=CONTENT&appId=2030022469359777"
ALIPAY_POSTS_URL = "https://c.alipay.com/page/content-creation/posts"

__all__ = [
    "ALIPAY_HOME_URL",
    "ALIPAY_PORTAL_HOME",
    "ALIPAY_LIFE_ACCOUNT_URL",
    "ALIPAY_POSTS_URL",
    "alipay_logger",
    "format_title_with_tags",
]


def _resolve_account_file(account_file: str | Path) -> str:
    path = Path(account_file).expanduser()
    if path.is_absolute():
        return str(path)

    if len(path.parts) == 1:
        return str((Path(BASE_DIR) / "cookies" / "alipay_uploader" / path).resolve())

    return str(path.resolve())


def format_title_with_tags(title: str, tags: list[str], max_length: int = 30) -> str:
    """支付宝生活号的标签是 #tag 格式，拼在标题末尾一起填入标题输入框。

    按标签边界截断：先保证标题完整，再逐个追加标签，加不下的**整个标签丢弃**，
    绝不留半个标签或裸 `#`。这避免触发支付宝"断字"优化项弹窗阻断发布。
    """
    if not tags:
        return title[:max_length]
    result = title
    for tag in tags:
        candidate = result + " #" + tag.strip("#")
        if len(candidate) > max_length:
            break
        result = candidate
    return result

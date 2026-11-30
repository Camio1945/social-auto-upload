# -*- coding: utf-8 -*-
"""视频号上传入口（仅做再导出，实现见同目录 base/video/note/login/common）。"""

from __future__ import annotations

from uploader.tencent_uploader.base import TencentBaseUploader
from uploader.tencent_uploader.common import (
    TENCENT_HOME_URL,
    TENCENT_LOGIN_URL,
    TENCENT_MANAGE_URL,
    TENCENT_PUBLISH_STRATEGY_IMMEDIATE,
    TENCENT_PUBLISH_STRATEGY_SCHEDULED,
    TENCENT_UPLOAD_URL,
    format_str_for_short_title,
    tencent_logger,
)
from uploader.tencent_uploader.login import (
    cookie_auth,
    get_tencent_cookie,
    tencent_cookie_gen,
    tencent_setup,
    weixin_setup,
)
from uploader.tencent_uploader.note import TencentNote
from uploader.tencent_uploader.video import TencentVideo

__all__ = [
    "TENCENT_HOME_URL",
    "TENCENT_LOGIN_URL",
    "TENCENT_MANAGE_URL",
    "TENCENT_PUBLISH_STRATEGY_IMMEDIATE",
    "TENCENT_PUBLISH_STRATEGY_SCHEDULED",
    "TENCENT_UPLOAD_URL",
    "TencentBaseUploader",
    "TencentNote",
    "TencentVideo",
    "cookie_auth",
    "format_str_for_short_title",
    "get_tencent_cookie",
    "tencent_cookie_gen",
    "tencent_logger",
    "tencent_setup",
    "weixin_setup",
]

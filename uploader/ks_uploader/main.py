# -*- coding: utf-8 -*-
"""快手发布入口。

实现拆在几个同包模块里：
  - common.py  常量、日志、页面小工具
  - login.py   扫码登录 / cookie 校验 / setup
  - base.py    视频与图文共用的基类
  - video.py   视频发布（KSVideo）
  - note.py    图文发布（KSNote）

这里统一转出，`from uploader.ks_uploader.main import KSVideo, KSNote, ks_setup, cookie_auth` 等
原有写法保持不变。
"""

from __future__ import annotations

from uploader.ks_uploader.base import KSBaseUploader
from uploader.ks_uploader.common import (
    KUAISHOU_COOKIE_INVALID_SELECTOR,
    KUAISHOU_LOGIN_URL,
    KUAISHOU_MANAGE_URL,
    KUAISHOU_MANAGE_URL_PATTERN,
    KUAISHOU_PUBLISH_ATTEMPTS,
    KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE,
    KUAISHOU_PUBLISH_STRATEGY_SCHEDULED,
    KUAISHOU_UPLOAD_TIMEOUT_SECONDS,
    KUAISHOU_UPLOAD_URL,
    KUAISHOU_UPLOAD_URL_PATTERN,
    _click_visible_publish_confirm,
    _msg,
    kuaishou_logger,
)
from uploader.ks_uploader.login import cookie_auth, get_ks_cookie, ks_setup
from uploader.ks_uploader.note import KSNote
from uploader.ks_uploader.video import KSVideo

__all__ = [
    "KSBaseUploader",
    "KSVideo",
    "KSNote",
    "KUAISHOU_COOKIE_INVALID_SELECTOR",
    "KUAISHOU_LOGIN_URL",
    "KUAISHOU_MANAGE_URL",
    "KUAISHOU_MANAGE_URL_PATTERN",
    "KUAISHOU_PUBLISH_ATTEMPTS",
    "KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE",
    "KUAISHOU_PUBLISH_STRATEGY_SCHEDULED",
    "KUAISHOU_UPLOAD_TIMEOUT_SECONDS",
    "KUAISHOU_UPLOAD_URL",
    "KUAISHOU_UPLOAD_URL_PATTERN",
    "_click_visible_publish_confirm",
    "_msg",
    "cookie_auth",
    "get_ks_cookie",
    "kuaishou_logger",
    "ks_setup",
]

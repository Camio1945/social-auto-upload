# -*- coding: utf-8 -*-
"""抖音发布入口。

实现拆在几个同包模块里：
  - common.py  常量、日志、native 点击等页面小工具
  - login.py   扫码登录 / cookie 校验 / setup
  - base.py    视频与图文共用的基类
  - video.py   视频发布（DouYinVideo）
  - note.py    图文发布（DouYinNote）

这里统一转出，`from uploader.douyin_uploader.main import DouYinVideo, douyin_setup` 等原有写法不变。
"""

from __future__ import annotations

from uploader.douyin_uploader.base import DouYinBaseUploader
from uploader.douyin_uploader.common import (
    DOUYIN_PUBLISH_STRATEGY_IMMEDIATE,
    DOUYIN_PUBLISH_STRATEGY_SCHEDULED,
    _build_login_result,
    _emit_qrcode_callback,
    _launch_options,
    _msg,
    _native_click,
    _read_verify_code,
    douyin_logger,
)
from uploader.douyin_uploader.login import cookie_auth, douyin_cookie_gen, douyin_setup
from uploader.douyin_uploader.note import DouYinNote
from uploader.douyin_uploader.video import DouYinVideo

__all__ = [
    "DOUYIN_PUBLISH_STRATEGY_IMMEDIATE",
    "DOUYIN_PUBLISH_STRATEGY_SCHEDULED",
    "DouYinBaseUploader",
    "DouYinNote",
    "DouYinVideo",
    "_build_login_result",
    "_emit_qrcode_callback",
    "_launch_options",
    "_msg",
    "_native_click",
    "_read_verify_code",
    "cookie_auth",
    "douyin_cookie_gen",
    "douyin_logger",
    "douyin_setup",
]

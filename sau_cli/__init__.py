# -*- coding: utf-8 -*-
"""social-auto-upload 命令行入口包。

对外只承诺 `main`；其余名字为兼容历史导入路径（`import sau_cli; sau_cli.dispatch`）而再导出。
"""

from __future__ import annotations

from sau_cli.accounts import check_alipay_account
from sau_cli.accounts import check_baijiahao_account
from sau_cli.accounts import check_bilibili_account
from sau_cli.accounts import check_douyin_account
from sau_cli.accounts import check_hupu_account
from sau_cli.accounts import check_kuaishou_account
from sau_cli.accounts import check_tencent_account
from sau_cli.accounts import check_weibo_account
from sau_cli.accounts import check_xiaohongshu_account
from sau_cli.accounts import check_youtube_account
from sau_cli.accounts import login_alipay_account
from sau_cli.accounts import login_baijiahao_account
from sau_cli.accounts import login_bilibili_account
from sau_cli.accounts import login_douyin_account
from sau_cli.accounts import login_hupu_account
from sau_cli.accounts import login_kuaishou_account
from sau_cli.accounts import login_tencent_account
from sau_cli.accounts import login_weibo_account
from sau_cli.accounts import login_xiaohongshu_account
from sau_cli.accounts import login_youtube_account
from sau_cli.app import build_parser
from sau_cli.app import main
from sau_cli.dispatch import dispatch
from sau_cli.helpers import add_runtime_flags
from sau_cli.helpers import existing_file_path
from sau_cli.helpers import has_interactive_terminal
from sau_cli.helpers import parse_image_files
from sau_cli.helpers import parse_schedule
from sau_cli.helpers import parse_tags
from sau_cli.helpers import resolve_account_file
from sau_cli.helpers import resolve_runtime_home
from sau_cli.helpers import schedule_value
from sau_cli.models import AlipayVideoUploadRequest
from sau_cli.models import BaijiahaoVideoUploadRequest
from sau_cli.models import BilibiliVideoUploadRequest
from sau_cli.models import DouyinNoteUploadRequest
from sau_cli.models import DouyinVideoUploadRequest
from sau_cli.models import HupuVideoUploadRequest
from sau_cli.models import KuaishouNoteUploadRequest
from sau_cli.models import KuaishouVideoUploadRequest
from sau_cli.models import TencentVideoUploadRequest
from sau_cli.models import WeiboVideoUploadRequest
from sau_cli.models import XiaohongshuNoteUploadRequest
from sau_cli.models import XiaohongshuVideoUploadRequest
from sau_cli.models import YouTubeVideoUploadRequest
from sau_cli.uploaders import upload_kuaishou_note
from sau_cli.uploaders import upload_kuaishou_video
from sau_cli.uploaders import upload_note
from sau_cli.uploaders import upload_video
from sau_cli.uploaders import upload_xiaohongshu_note
from sau_cli.uploaders import upload_xiaohongshu_video
from sau_cli.uploaders_extra import upload_alipay_video
from sau_cli.uploaders_extra import upload_baijiahao_video
from sau_cli.uploaders_extra import upload_bilibili_video
from sau_cli.uploaders_extra import upload_hupu_video
from sau_cli.uploaders_extra import upload_tencent_video
from sau_cli.uploaders_extra import upload_weibo_video
from sau_cli.uploaders_extra import upload_youtube_video
from uploader.douyin_uploader.main import DOUYIN_PUBLISH_STRATEGY_IMMEDIATE
from uploader.douyin_uploader.main import DOUYIN_PUBLISH_STRATEGY_SCHEDULED
from uploader.douyin_uploader.main import DouYinVideo
from uploader.bilibili_uploader.runtime import run_biliup_command
from uploader.tencent_uploader.main import TENCENT_PUBLISH_STRATEGY_IMMEDIATE
from uploader.tencent_uploader.main import TENCENT_PUBLISH_STRATEGY_SCHEDULED
from uploader.tencent_uploader.main import TencentVideo
from uploader.tencent_uploader.main import tencent_setup

__all__ = [
    "AlipayVideoUploadRequest",
    "BaijiahaoVideoUploadRequest",
    "BilibiliVideoUploadRequest",
    "DOUYIN_PUBLISH_STRATEGY_IMMEDIATE",
    "DOUYIN_PUBLISH_STRATEGY_SCHEDULED",
    "DouYinVideo",
    "DouyinNoteUploadRequest",
    "DouyinVideoUploadRequest",
    "HupuVideoUploadRequest",
    "KuaishouNoteUploadRequest",
    "KuaishouVideoUploadRequest",
    "TENCENT_PUBLISH_STRATEGY_IMMEDIATE",
    "TENCENT_PUBLISH_STRATEGY_SCHEDULED",
    "TencentVideo",
    "TencentVideoUploadRequest",
    "WeiboVideoUploadRequest",
    "XiaohongshuNoteUploadRequest",
    "XiaohongshuVideoUploadRequest",
    "YouTubeVideoUploadRequest",
    "add_runtime_flags",
    "build_parser",
    "check_alipay_account",
    "check_baijiahao_account",
    "check_bilibili_account",
    "check_douyin_account",
    "check_hupu_account",
    "check_kuaishou_account",
    "check_tencent_account",
    "check_weibo_account",
    "check_xiaohongshu_account",
    "check_youtube_account",
    "dispatch",
    "existing_file_path",
    "has_interactive_terminal",
    "login_alipay_account",
    "login_baijiahao_account",
    "login_bilibili_account",
    "login_douyin_account",
    "login_hupu_account",
    "login_kuaishou_account",
    "login_tencent_account",
    "login_weibo_account",
    "login_xiaohongshu_account",
    "login_youtube_account",
    "main",
    "parse_image_files",
    "parse_schedule",
    "parse_tags",
    "resolve_account_file",
    "resolve_runtime_home",
    "run_biliup_command",
    "schedule_value",
    "tencent_setup",
    "upload_alipay_video",
    "upload_baijiahao_video",
    "upload_bilibili_video",
    "upload_hupu_video",
    "upload_kuaishou_note",
    "upload_kuaishou_video",
    "upload_note",
    "upload_tencent_video",
    "upload_video",
    "upload_weibo_video",
    "upload_xiaohongshu_note",
    "upload_xiaohongshu_video",
    "upload_youtube_video",
]

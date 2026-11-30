# -*- coding: utf-8 -*-
"""为各平台注册子命令与参数（按平台拆分，每个平台一个函数）。"""

from __future__ import annotations

import argparse

from sau_cli.helpers import SCHEDULE_FORMAT
from sau_cli.helpers import add_runtime_flags
from sau_cli.helpers import existing_file_path
from sau_cli.helpers import schedule_value

SCHEDULE_HELP = SCHEDULE_FORMAT.replace("%", "%%")
COLLECTION_HELP = "Optional collection name to add the work into (must already exist)"
TAGS_HELP = "Comma-separated tags, such as tag1,tag2"
ACCOUNT_HELP = "{label} user-defined account_name"


def _account(parser: argparse.ArgumentParser, label: str) -> None:
    parser.add_argument("--account", required=True, help=ACCOUNT_HELP.format(label=label))


def _login_check(actions, label: str, runtime_flags: bool = True, account_label: str | None = None) -> None:
    for action_name in ("login", "check"):
        action_parser = actions.add_parser(action_name, help=f"{label} {action_name}")
        _account(action_parser, account_label or label)
        if action_name == "login" and runtime_flags:
            add_runtime_flags(action_parser)


def _video_common(parser: argparse.ArgumentParser, label: str, title_help: str = "Video title") -> None:
    _account(parser, label)
    parser.add_argument("--file", required=True, type=existing_file_path, help="Video file path")
    parser.add_argument("--title", required=True, help=title_help)
    parser.add_argument("--desc", default="", help="Optional video description")
    parser.add_argument("--tags", default="", help=TAGS_HELP)


def _note_common(parser: argparse.ArgumentParser, label: str) -> None:
    _account(parser, label)
    parser.add_argument("--images", required=True, nargs="+", type=existing_file_path, help="Image file paths")
    parser.add_argument("--title", required=True, help="Note title")
    parser.add_argument("--note", default="", help="Optional note content")
    parser.add_argument("--tags", default="", help=TAGS_HELP)


def _schedule(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--schedule", type=schedule_value, help=f"Schedule time in {SCHEDULE_HELP}")


def _thumbnail(parser: argparse.ArgumentParser, help_text: str = "Optional thumbnail path") -> None:
    parser.add_argument("--thumbnail", type=existing_file_path, help=help_text)


def _add_douyin(platforms) -> None:
    actions = platforms.add_parser("douyin", help="Douyin operations").add_subparsers(dest="action", required=True)
    _login_check(actions, "Douyin")

    video = actions.add_parser("upload-video", help="Upload one video to Douyin")
    _video_common(video, "Douyin")
    _schedule(video)
    _thumbnail(video, "Optional 3:4 portrait thumbnail path")
    video.add_argument("--thumbnail-landscape", type=existing_file_path, help="Optional 4:3 landscape thumbnail path")
    video.add_argument("--thumbnail-portrait", type=existing_file_path, help="Optional 3:4 portrait thumbnail path")
    video.add_argument("--product-link", default="", help="Optional product link")
    video.add_argument("--product-title", default="", help="Optional product title")
    video.add_argument(
        "--declaration", help="Exact Douyin self-declaration option text; defaults to 内容为个人观点或见解"
    )
    video.add_argument("--collection", default=None, help=COLLECTION_HELP)
    add_runtime_flags(video)

    note = actions.add_parser("upload-note", help="Upload one note to Douyin")
    _note_common(note, "Douyin")
    note.add_argument("--notef", default="", help="Read note content from file (txt/md)")
    note.add_argument("--bgm", default="", help="BGM music name to search and select")
    _schedule(note)
    add_runtime_flags(note)


def _add_kuaishou(platforms) -> None:
    actions = platforms.add_parser("kuaishou", help="Kuaishou operations").add_subparsers(dest="action", required=True)
    _login_check(actions, "Kuaishou")

    video = actions.add_parser("upload-video", help="Upload one video to Kuaishou")
    _video_common(video, "Kuaishou")
    _schedule(video)
    _thumbnail(video)
    video.add_argument("--collection", default=None, help=COLLECTION_HELP)
    add_runtime_flags(video)

    note = actions.add_parser("upload-note", help="Upload one note to Kuaishou")
    _note_common(note, "Kuaishou")
    _schedule(note)
    add_runtime_flags(note)


def _add_xiaohongshu(platforms) -> None:
    parser = platforms.add_parser("xiaohongshu", help="Xiaohongshu operations")
    actions = parser.add_subparsers(dest="action", required=True)
    _login_check(actions, "Xiaohongshu")

    video = actions.add_parser("upload-video", help="Upload one video to Xiaohongshu")
    _video_common(video, "Xiaohongshu")
    _schedule(video)
    _thumbnail(video)
    add_runtime_flags(video)

    note = actions.add_parser("upload-note", help="Upload one note to Xiaohongshu")
    _note_common(note, "Xiaohongshu")
    _schedule(note)
    add_runtime_flags(note)


def _add_bilibili(platforms) -> None:
    actions = platforms.add_parser("bilibili", help="Bilibili operations").add_subparsers(dest="action", required=True)
    _login_check(actions, "Bilibili", runtime_flags=False)

    video = actions.add_parser("upload-video", help="Upload one video to Bilibili")
    _account(video, "Bilibili")
    video.add_argument("--file", required=True, type=existing_file_path, help="Video file path")
    video.add_argument("--title", required=True, help="Video title")
    video.add_argument("--desc", required=True, help="Video description")
    video.add_argument("--tid", required=True, type=int, help="Bilibili category id")
    video.add_argument("--tags", default="", help=TAGS_HELP)
    _thumbnail(video, "Optional Bilibili cover image path")
    _schedule(video)


def _add_tencent(platforms) -> None:
    parser = platforms.add_parser("tencent", help="Tencent/WeChat Channels operations")
    actions = parser.add_subparsers(dest="action", required=True)
    _login_check(actions, "Tencent/WeChat Channels", account_label="Tencent")

    video = actions.add_parser("upload-video", help="Upload one video to WeChat Channels")
    _video_common(video, "Tencent")
    _schedule(video)
    _thumbnail(video, "Optional 3:4 portrait thumbnail path")
    video.add_argument("--thumbnail-landscape", type=existing_file_path, help="Optional 4:3 landscape thumbnail path")
    video.add_argument("--thumbnail-portrait", type=existing_file_path, help="Optional 3:4 portrait thumbnail path")
    video.add_argument("--short-title", help="Optional WeChat Channels short title")
    video.add_argument("--category", help="Optional original content category")
    video.add_argument("--draft", action="store_true", help="Save as draft instead of publishing")
    video.add_argument("--collection", default=None, help=COLLECTION_HELP)
    add_runtime_flags(video)


def _add_alipay(platforms) -> None:
    parser = platforms.add_parser("alipay", help="Alipay life account operations")
    actions = parser.add_subparsers(dest="action", required=True)
    _login_check(actions, "Alipay")

    video = actions.add_parser("upload-video", help="Upload one video to Alipay")
    _video_common(video, "Alipay")
    _thumbnail(video, "Optional cover image path")
    video.add_argument("--collection", default=None, help=COLLECTION_HELP)
    add_runtime_flags(video)


def _add_weibo(platforms) -> None:
    actions = platforms.add_parser("weibo", help="Sina Weibo operations").add_subparsers(dest="action", required=True)
    _login_check(actions, "Weibo")

    video = actions.add_parser("upload-video", help="Upload one video to Weibo")
    _video_common(video, "Weibo", title_help="Video title (max 30 chars)")
    _thumbnail(video, "Optional cover image path (<5MB)")
    video.add_argument("--collection", default=None, help="Optional collection name")
    add_runtime_flags(video)


def _add_hupu(platforms) -> None:
    actions = platforms.add_parser("hupu", help="Hupu (虎扑) operations").add_subparsers(dest="action", required=True)
    _login_check(actions, "Hupu")

    video = actions.add_parser("upload-video", help="Upload one video to Hupu")
    _video_common(video, "Hupu", title_help="Video title (4-40 chars)")
    _thumbnail(video, "Optional cover image path")
    add_runtime_flags(video)


def _add_youtube(platforms) -> None:
    parser = platforms.add_parser("youtube", help="YouTube operations")
    actions = parser.add_subparsers(dest="action", required=True)
    _login_check(actions, "YouTube")

    video = actions.add_parser("upload-video", help="Upload one video to YouTube")
    _video_common(video, "YouTube", title_help="Video title (<=100 chars)")
    _thumbnail(video)
    video.add_argument("--playlist", help="Optional playlist name to add the video to (for series)")
    video.add_argument(
        "--visibility", default="public", choices=["public", "unlisted", "private"], help="Video visibility"
    )
    add_runtime_flags(video)


def _add_baijiahao(platforms) -> None:
    parser = platforms.add_parser("baijiahao", help="Baidu Baijiahao operations")
    actions = parser.add_subparsers(dest="action", required=True)
    _login_check(actions, "Baijiahao")

    video = actions.add_parser("upload-video", help="Upload one video to Baijiahao")
    _video_common(video, "Baijiahao")
    _thumbnail(video, "Optional cover image path")
    video.add_argument("--collection", default=None, help="Optional collection name")
    add_runtime_flags(video)


PLATFORM_BUILDERS = (
    _add_douyin,
    _add_kuaishou,
    _add_xiaohongshu,
    _add_bilibili,
    _add_tencent,
    _add_alipay,
    _add_weibo,
    _add_hupu,
    _add_youtube,
    _add_baijiahao,
)

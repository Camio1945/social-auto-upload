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
SIMPLE_COLLECTION_HELP = "Optional collection name"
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


def _platform_actions(platforms, name: str, help_text: str, label: str, **login_flags):
    """建平台子命令与 login/check 两个动作，返回动作子解析器。"""
    subparsers = platforms.add_parser(name, help=help_text).add_subparsers(dest="action", required=True)
    _login_check(subparsers, label, **login_flags)
    return subparsers


def _video_parser(actions, label: str, title_help: str = "Video title") -> argparse.ArgumentParser:
    video = actions.add_parser("upload-video", help=f"Upload one video to {label}")
    _video_common(video, label, title_help)
    return video


def _note_parser(actions, label: str) -> argparse.ArgumentParser:
    note = actions.add_parser("upload-note", help=f"Upload one note to {label}")
    _note_common(note, label)
    return note


def _simple_video_platform(
    platforms,
    name: str,
    label: str,
    help_text: str,
    title_help: str = "Video title",
    thumbnail_help: str = "Optional thumbnail path",
    collection_help: str | None = None,
) -> None:
    """单视频平台：一个 upload-video，可选 --collection。"""
    actions = _platform_actions(platforms, name, help_text, label)
    video = _video_parser(actions, label, title_help)
    _thumbnail(video, thumbnail_help)
    if collection_help:
        video.add_argument("--collection", default=None, help=collection_help)
    add_runtime_flags(video)


def _add_douyin(platforms) -> None:
    actions = _platform_actions(platforms, "douyin", "Douyin operations", "Douyin")

    video = _video_parser(actions, "Douyin")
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

    note = _note_parser(actions, "Douyin")
    note.add_argument("--notef", default="", help="Read note content from file (txt/md)")
    note.add_argument("--bgm", default="", help="BGM music name to search and select")
    _schedule(note)
    add_runtime_flags(note)


def _add_kuaishou(platforms) -> None:
    actions = _platform_actions(platforms, "kuaishou", "Kuaishou operations", "Kuaishou")

    video = _video_parser(actions, "Kuaishou")
    _schedule(video)
    _thumbnail(video)
    video.add_argument("--collection", default=None, help=COLLECTION_HELP)
    add_runtime_flags(video)

    note = _note_parser(actions, "Kuaishou")
    _schedule(note)
    add_runtime_flags(note)


def _add_xiaohongshu(platforms) -> None:
    actions = _platform_actions(platforms, "xiaohongshu", "Xiaohongshu operations", "Xiaohongshu")

    video = _video_parser(actions, "Xiaohongshu")
    _schedule(video)
    _thumbnail(video)
    add_runtime_flags(video)

    note = _note_parser(actions, "Xiaohongshu")
    _schedule(note)
    add_runtime_flags(note)


def _add_bilibili(platforms) -> None:
    actions = _platform_actions(platforms, "bilibili", "Bilibili operations", "Bilibili", runtime_flags=False)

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
    actions = _platform_actions(
        platforms, "tencent", "Tencent/WeChat Channels operations", "Tencent/WeChat Channels", account_label="Tencent"
    )

    video = _video_parser(actions, "Tencent", title_help="Video title")
    _schedule(video)
    _thumbnail(video, "Optional 3:4 portrait thumbnail path")
    video.add_argument("--thumbnail-landscape", type=existing_file_path, help="Optional 4:3 landscape thumbnail path")
    video.add_argument("--thumbnail-portrait", type=existing_file_path, help="Optional 3:4 portrait thumbnail path")
    video.add_argument("--short-title", help="Optional WeChat Channels short title")
    video.add_argument("--category", help="Optional original content category")
    video.add_argument("--draft", action="store_true", help="Save as draft instead of publishing")
    video.add_argument("--collection", default=None, help=COLLECTION_HELP)
    add_runtime_flags(video)


def _add_youtube(platforms) -> None:
    actions = _platform_actions(platforms, "youtube", "YouTube operations", "YouTube")

    video = _video_parser(actions, "YouTube", title_help="Video title (<=100 chars)")
    _thumbnail(video)
    video.add_argument("--playlist", help="Optional playlist name to add the video to (for series)")
    video.add_argument(
        "--visibility", default="public", choices=["public", "unlisted", "private"], help="Video visibility"
    )
    add_runtime_flags(video)


# 只有一个 upload-video 的平台：差异全在参数文案上，用表驱动即可
SIMPLE_VIDEO_PLATFORMS = {
    "alipay": {
        "label": "Alipay",
        "help_text": "Alipay life account operations",
        "thumbnail_help": "Optional cover image path",
        "collection_help": SIMPLE_COLLECTION_HELP,
    },
    "weibo": {
        "label": "Weibo",
        "help_text": "Sina Weibo operations",
        "title_help": "Video title (max 30 chars)",
        "thumbnail_help": "Optional cover image path (<5MB)",
        "collection_help": SIMPLE_COLLECTION_HELP,
    },
    "hupu": {
        "label": "Hupu",
        "help_text": "Hupu (虎扑) operations",
        "title_help": "Video title (4-40 chars)",
        "thumbnail_help": "Optional cover image path",
    },
    "baijiahao": {
        "label": "Baijiahao",
        "help_text": "Baidu Baijiahao operations",
        "thumbnail_help": "Optional cover image path",
        "collection_help": SIMPLE_COLLECTION_HELP,
    },
}


def _add_simple_video_platforms(platforms) -> None:
    for name, options in SIMPLE_VIDEO_PLATFORMS.items():
        _simple_video_platform(platforms, name, **options)


PLATFORM_BUILDERS = (
    _add_douyin,
    _add_kuaishou,
    _add_xiaohongshu,
    _add_bilibili,
    _add_tencent,
    _add_youtube,
    _add_simple_video_platforms,
)

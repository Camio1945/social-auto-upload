# -*- coding: utf-8 -*-
"""把解析后的命令行参数分发到各平台的动作实现。"""

from __future__ import annotations

import argparse
import sys

from functools import partial
from pathlib import Path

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
from sau_cli.helpers import parse_image_files
from sau_cli.helpers import parse_tags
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
from uploader.douyin_uploader.main import DOUYIN_PUBLISH_STRATEGY_IMMEDIATE, DOUYIN_PUBLISH_STRATEGY_SCHEDULED
from uploader.ks_uploader.main import KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE, KUAISHOU_PUBLISH_STRATEGY_SCHEDULED
from uploader.tencent_uploader.main import TENCENT_PUBLISH_STRATEGY_IMMEDIATE, TENCENT_PUBLISH_STRATEGY_SCHEDULED
from uploader.xiaohongshu_uploader.main import (
    XIAOHONGSHU_PUBLISH_STRATEGY_IMMEDIATE,
    XIAOHONGSHU_PUBLISH_STRATEGY_SCHEDULED,
)

XIAOHONGSHU_MAX_TAGS = 10


async def _run_account_action(args, label: str, login_fn, check_fn) -> int | None:
    """处理 login / check 两个通用动作；遇到 upload-* 时返回 None 交回调用方。"""
    if args.action == "login":
        result = await login_fn(args.account, headless=getattr(args, "headless", True))
        if not result["success"]:
            raise RuntimeError(result["message"])
        print(f"{label} login flow completed: {result['account_file']}")
        return 0

    if args.action == "check":
        is_valid = await check_fn(args.account)
        print("valid" if is_valid else "invalid")
        return 0 if is_valid else 1

    return None


def _douyin_note_content(args) -> str | None:
    """--notef 优先：从文件读取正文，文件不存在时打印错误并返回 None。"""
    if not args.notef:
        return args.note
    note_file = Path(args.notef)
    if not note_file.exists():
        print(f"错误：文件不存在: {note_file}", file=sys.stderr)
        return None
    return note_file.read_text(encoding="utf-8")


def _xiaohongshu_tags(args) -> list[str] | None:
    parsed_tags = parse_tags(args.tags)
    if len(parsed_tags) > XIAOHONGSHU_MAX_TAGS:
        print(f"错误：小红书标签最多 10 个，当前提供了 {len(parsed_tags)} 个: {parsed_tags}", file=sys.stderr)
        return None
    return parsed_tags


def _douyin_video_request(args, publish_strategy: str) -> DouyinVideoUploadRequest:
    return DouyinVideoUploadRequest(
        account_name=args.account,
        video_file=args.file,
        title=args.title,
        description=args.desc,
        tags=parse_tags(args.tags),
        publish_date=args.schedule or 0,
        thumbnail_file=args.thumbnail,
        thumbnail_landscape_file=args.thumbnail_landscape,
        thumbnail_portrait_file=args.thumbnail_portrait,
        product_link=args.product_link,
        product_title=args.product_title,
        declaration=args.declaration,
        publish_strategy=publish_strategy,
        debug=args.debug,
        headless=args.headless,
        collection_name=args.collection,
    )


def _douyin_note_request(args, note_content: str, publish_strategy: str) -> DouyinNoteUploadRequest:
    return DouyinNoteUploadRequest(
        account_name=args.account,
        image_files=parse_image_files(args.images),
        title=args.title,
        note=note_content,
        tags=parse_tags(args.tags),
        publish_date=args.schedule or 0,
        publish_strategy=publish_strategy,
        debug=args.debug,
        headless=args.headless,
        bgm=args.bgm or "",
    )


async def dispatch_douyin(args) -> int:
    done = await _run_account_action(args, "Douyin", login_douyin_account, check_douyin_account)
    if done is not None:
        return done

    publish_strategy = DOUYIN_PUBLISH_STRATEGY_SCHEDULED if args.schedule else DOUYIN_PUBLISH_STRATEGY_IMMEDIATE

    if args.action == "upload-video":
        request = _douyin_video_request(args, publish_strategy)
        await upload_video(request)
        print(f"Douyin video upload submitted: {request.video_file}")
        return 0

    if args.action == "upload-note":
        # 如果指定了 --notef，读取文件内容作为 note
        note_content = _douyin_note_content(args)
        if note_content is None:
            return 1
        request = _douyin_note_request(args, note_content, publish_strategy)
        await upload_note(request)
        print(f"Douyin note upload submitted: {len(request.image_files)} images")
        return 0

    raise RuntimeError(f"Unsupported Douyin action: {args.action}")


async def dispatch_kuaishou(args) -> int:
    done = await _run_account_action(args, "Kuaishou", login_kuaishou_account, check_kuaishou_account)
    if done is not None:
        return done

    publish_strategy = KUAISHOU_PUBLISH_STRATEGY_SCHEDULED if args.schedule else KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE

    if args.action == "upload-video":
        request = KuaishouVideoUploadRequest(
            account_name=args.account,
            video_file=args.file,
            title=args.title,
            description=args.desc,
            tags=parse_tags(args.tags),
            publish_date=args.schedule or 0,
            thumbnail_file=args.thumbnail,
            publish_strategy=publish_strategy,
            debug=args.debug,
            headless=args.headless,
            collection_name=args.collection,
        )
        await upload_kuaishou_video(request)
        print(f"Kuaishou video upload submitted: {request.video_file}")
        return 0

    if args.action == "upload-note":
        request = KuaishouNoteUploadRequest(
            account_name=args.account,
            image_files=parse_image_files(args.images),
            title=args.title,
            note=args.note,
            tags=parse_tags(args.tags),
            publish_date=args.schedule or 0,
            publish_strategy=publish_strategy,
            debug=args.debug,
            headless=args.headless,
        )
        await upload_kuaishou_note(request)
        print(f"Kuaishou note upload submitted: {len(request.image_files)} images")
        return 0

    raise RuntimeError(f"Unsupported Kuaishou action: {args.action}")


def _xiaohongshu_video_request(args, publish_strategy: str, tags: list[str]) -> XiaohongshuVideoUploadRequest:
    return XiaohongshuVideoUploadRequest(
        account_name=args.account,
        video_file=args.file,
        title=args.title,
        description=args.desc,
        tags=tags,
        publish_date=args.schedule or 0,
        thumbnail_file=args.thumbnail,
        publish_strategy=publish_strategy,
        debug=args.debug,
        headless=args.headless,
    )


def _xiaohongshu_note_request(args, publish_strategy: str, tags: list[str]) -> XiaohongshuNoteUploadRequest:
    return XiaohongshuNoteUploadRequest(
        account_name=args.account,
        image_files=parse_image_files(args.images),
        title=args.title,
        note=args.note,
        tags=tags,
        publish_date=args.schedule or 0,
        publish_strategy=publish_strategy,
        debug=args.debug,
        headless=args.headless,
    )


async def dispatch_xiaohongshu(args) -> int:
    done = await _run_account_action(args, "Xiaohongshu", login_xiaohongshu_account, check_xiaohongshu_account)
    if done is not None:
        return done

    publish_strategy = (
        XIAOHONGSHU_PUBLISH_STRATEGY_SCHEDULED if args.schedule else XIAOHONGSHU_PUBLISH_STRATEGY_IMMEDIATE
    )
    if args.action not in {"upload-video", "upload-note"}:
        raise RuntimeError(f"Unsupported Xiaohongshu action: {args.action}")

    parsed_tags = _xiaohongshu_tags(args)
    if parsed_tags is None:
        return 1

    if args.action == "upload-video":
        request = _xiaohongshu_video_request(args, publish_strategy, parsed_tags)
        await upload_xiaohongshu_video(request)
        print(f"Xiaohongshu video upload submitted: {request.video_file}")
        return 0

    request = _xiaohongshu_note_request(args, publish_strategy, parsed_tags)
    await upload_xiaohongshu_note(request)
    print(f"Xiaohongshu note upload submitted: {len(request.image_files)} images")
    return 0


async def dispatch_bilibili(args) -> int:
    if args.action == "login":
        result = await login_bilibili_account(args.account)
        if not result["success"]:
            raise RuntimeError(result["message"])
        print(f"Bilibili login flow completed: {result['account_file']}")
        return 0

    if args.action == "check":
        is_valid = await check_bilibili_account(args.account)
        print("valid" if is_valid else "invalid")
        return 0 if is_valid else 1

    if args.action == "upload-video":
        request = BilibiliVideoUploadRequest(
            account_name=args.account,
            video_file=args.file,
            title=args.title,
            description=args.desc,
            tid=args.tid,
            tags=parse_tags(args.tags),
            publish_date=args.schedule or 0,
            thumbnail_file=args.thumbnail,
        )
        await upload_bilibili_video(request)
        print(f"Bilibili video upload submitted: {request.video_file}")
        return 0

    raise RuntimeError(f"Unsupported Bilibili action: {args.action}")


async def dispatch_tencent(args) -> int:
    done = await _run_account_action(args, "Tencent/WeChat Channels", login_tencent_account, check_tencent_account)
    if done is not None:
        return done

    publish_strategy = TENCENT_PUBLISH_STRATEGY_SCHEDULED if args.schedule else TENCENT_PUBLISH_STRATEGY_IMMEDIATE

    if args.action == "upload-video":
        request = TencentVideoUploadRequest(
            account_name=args.account,
            video_file=args.file,
            title=args.title,
            description=args.desc,
            tags=parse_tags(args.tags),
            publish_date=args.schedule or 0,
            thumbnail_file=args.thumbnail,
            thumbnail_landscape_file=args.thumbnail_landscape,
            thumbnail_portrait_file=args.thumbnail_portrait,
            short_title=args.short_title,
            category=args.category,
            is_draft=args.draft,
            publish_strategy=publish_strategy,
            debug=args.debug,
            headless=args.headless,
            collection_name=args.collection,
        )
        await upload_tencent_video(request)
        print(f"Tencent/WeChat Channels video upload submitted: {request.video_file}")
        return 0

    raise RuntimeError(f"Unsupported Tencent/WeChat Channels action: {args.action}")


async def dispatch_simple_video(args, label, login_fn, check_fn, upload_fn, request_cls, with_collection=True) -> int:
    """单视频平台（支付宝/微博/虎扑/百家号）：login/check + 一个 upload-video。"""
    done = await _run_account_action(args, label, login_fn, check_fn)
    if done is not None:
        return done

    if args.action == "upload-video":
        fields = dict(
            account_name=args.account,
            video_file=args.file,
            title=args.title,
            description=args.desc,
            tags=parse_tags(args.tags),
            thumbnail_file=args.thumbnail,
            debug=args.debug,
            headless=args.headless,
        )
        if with_collection:
            fields["collection_name"] = getattr(args, "collection", None)
        request = request_cls(**fields)
        await upload_fn(request)
        print(f"{label} video upload submitted: {request.video_file}")
        return 0

    raise RuntimeError(f"Unsupported {label} action: {args.action}")


async def dispatch_youtube(args) -> int:
    done = await _run_account_action(args, "YouTube", login_youtube_account, check_youtube_account)
    if done is not None:
        return done

    if args.action == "upload-video":
        request = YouTubeVideoUploadRequest(
            account_name=args.account,
            video_file=args.file,
            title=args.title,
            description=args.desc,
            tags=parse_tags(args.tags),
            thumbnail_file=args.thumbnail,
            playlist=args.playlist,
            visibility=args.visibility,
            debug=args.debug,
            headless=args.headless,
        )
        await upload_youtube_video(request)
        print(f"YouTube video upload submitted: {request.video_file}")
        return 0

    raise RuntimeError(f"Unsupported YouTube action: {args.action}")


PLATFORM_HANDLERS = {
    "douyin": dispatch_douyin,
    "kuaishou": dispatch_kuaishou,
    "xiaohongshu": dispatch_xiaohongshu,
    "bilibili": dispatch_bilibili,
    "tencent": dispatch_tencent,
    "youtube": dispatch_youtube,
    "alipay": partial(
        dispatch_simple_video,
        label="Alipay",
        login_fn=login_alipay_account,
        check_fn=check_alipay_account,
        upload_fn=upload_alipay_video,
        request_cls=AlipayVideoUploadRequest,
    ),
    "weibo": partial(
        dispatch_simple_video,
        label="Weibo",
        login_fn=login_weibo_account,
        check_fn=check_weibo_account,
        upload_fn=upload_weibo_video,
        request_cls=WeiboVideoUploadRequest,
    ),
    "hupu": partial(
        dispatch_simple_video,
        label="Hupu",
        login_fn=login_hupu_account,
        check_fn=check_hupu_account,
        upload_fn=upload_hupu_video,
        request_cls=HupuVideoUploadRequest,
        with_collection=False,
    ),
    "baijiahao": partial(
        dispatch_simple_video,
        label="Baijiahao",
        login_fn=login_baijiahao_account,
        check_fn=check_baijiahao_account,
        upload_fn=upload_baijiahao_video,
        request_cls=BaijiahaoVideoUploadRequest,
    ),
}


async def dispatch(args: argparse.Namespace) -> int:
    handler = PLATFORM_HANDLERS.get(args.platform)
    if handler is None:
        raise RuntimeError(f"Unsupported platform: {args.platform}")
    return await handler(args)

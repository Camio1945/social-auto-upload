"""CLI 分发：各平台动作到实现函数的映射与参数装配。"""

import argparse
import asyncio
import importlib
from pathlib import Path

import pytest

# 包级 __init__ 导出了同名函数，这里必须拿模块本体
dispatch = importlib.import_module("sau_cli.dispatch")


def _args(**overrides):
    base = dict(
        platform="douyin",
        action="upload-video",
        account="小号",
        file=Path("a.mp4"),
        title="标题",
        desc="描述",
        tags="#一,二",
        schedule=0,
        thumbnail=None,
        thumbnail_landscape=None,
        thumbnail_portrait=None,
        product_link="",
        product_title="",
        declaration=None,
        debug=True,
        headless=True,
        collection=None,
        images=[],
        note=None,
        notef=None,
        bgm="",
        tid=1,
        playlist="",
        visibility="public",
        short_title=None,
        category=None,
        draft=False,
    )
    base.update(overrides)
    return argparse.Namespace(**base)


@pytest.fixture
def captured(monkeypatch):
    """把各平台的动作函数换成记录器，只看分发与参数。"""
    calls = {}

    def recorder(name):
        def run(*args, **kwargs):
            calls[name] = (args, kwargs)
            if name.startswith("login"):
                return {"success": True, "account_file": "account.json"}
            if name.startswith("check"):
                return True
            return None

        async def arun(*args, **kwargs):
            return run(*args, **kwargs)

        return arun

    for name in (
        "login_douyin_account",
        "check_douyin_account",
        "login_kuaishou_account",
        "check_kuaishou_account",
        "login_xiaohongshu_account",
        "check_xiaohongshu_account",
        "login_bilibili_account",
        "check_bilibili_account",
        "login_tencent_account",
        "check_tencent_account",
        "login_youtube_account",
        "check_youtube_account",
        "upload_video",
        "upload_note",
        "upload_kuaishou_video",
        "upload_kuaishou_note",
        "upload_xiaohongshu_video",
        "upload_xiaohongshu_note",
        "upload_bilibili_video",
        "upload_tencent_video",
        "upload_youtube_video",
    ):
        monkeypatch.setattr(dispatch, name, recorder(name))
    return calls


def test_login_success_returns_zero(captured):
    assert asyncio.run(dispatch.dispatch_douyin(_args(action="login"))) == 0
    assert captured["login_douyin_account"][1] == {"headless": True}


def test_login_failure_raises(captured, monkeypatch):
    async def failing(account, headless=True):
        return {"success": False, "message": "扫码超时"}

    monkeypatch.setattr(dispatch, "login_douyin_account", failing)

    with pytest.raises(RuntimeError, match="扫码超时"):
        asyncio.run(dispatch.dispatch_douyin(_args(action="login")))


@pytest.mark.parametrize(("valid", "expected"), [(True, 0), (False, 1)])
def test_check_maps_validity_to_exit_code(captured, monkeypatch, valid, expected):
    async def check(_account):
        return valid

    monkeypatch.setattr(dispatch, "check_kuaishou_account", check)

    assert asyncio.run(dispatch.dispatch_kuaishou(_args(platform="kuaishou", action="check"))) == expected


def test_douyin_video_upload_builds_request(captured):
    assert asyncio.run(dispatch.dispatch_douyin(_args())) == 0

    _args_seen, _kwargs = captured["upload_video"]
    request = _args_seen[0]
    assert request.title == "标题"
    assert request.tags == ["一", "二"]
    assert request.video_file == Path("a.mp4")


def test_douyin_note_uses_file_content(captured, tmp_path):
    note_file = tmp_path / "note.txt"
    note_file.write_text("正文", encoding="utf-8")

    assert asyncio.run(dispatch.dispatch_douyin(_args(action="upload-note", notef=str(note_file)))) == 0
    assert captured["upload_note"][0][0].note == "正文"


def test_douyin_note_reports_missing_file(captured, tmp_path):
    code = asyncio.run(dispatch.dispatch_douyin(_args(action="upload-note", notef=str(tmp_path / "none.txt"))))

    assert code == 1
    assert "upload_note" not in captured


def test_kuaishou_note_upload(captured):
    code = asyncio.run(
        dispatch.dispatch_kuaishou(_args(platform="kuaishou", action="upload-note", images=[Path("i.png")]))
    )

    assert code == 0
    assert captured["upload_kuaishou_note"][0][0].image_files == [Path("i.png")]


@pytest.mark.parametrize("action", ["upload-video", "upload-note"])
def test_xiaohongshu_rejects_too_many_tags(captured, action):
    args = _args(platform="xiaohongshu", action=action, tags=",".join(f"t{index}" for index in range(11)))

    assert asyncio.run(dispatch.dispatch_xiaohongshu(args)) == 1


def test_xiaohongshu_video_upload(captured):
    code = asyncio.run(dispatch.dispatch_xiaohongshu(_args(platform="xiaohongshu")))

    assert code == 0
    assert captured["upload_xiaohongshu_video"][0][0].tags == ["一", "二"]


def test_bilibili_upload_and_unsupported_action(captured):
    assert asyncio.run(dispatch.dispatch_bilibili(_args(platform="bilibili"))) == 0
    assert captured["upload_bilibili_video"][0][0].tid == 1

    with pytest.raises(RuntimeError, match="Unsupported Bilibili action"):
        asyncio.run(dispatch.dispatch_bilibili(_args(platform="bilibili", action="delete")))


def test_tencent_upload_and_unsupported_action(captured):
    assert asyncio.run(dispatch.dispatch_tencent(_args(platform="tencent"))) == 0
    assert captured["upload_tencent_video"][0][0].title == "标题"

    with pytest.raises(RuntimeError, match="Unsupported Tencent"):
        asyncio.run(dispatch.dispatch_tencent(_args(platform="tencent", action="delete")))


def test_youtube_upload(captured):
    assert asyncio.run(dispatch.dispatch_youtube(_args(platform="youtube"))) == 0
    assert captured["upload_youtube_video"][0][0].visibility == "public"


def test_simple_video_platform_passes_collection_when_supported(captured, monkeypatch):
    seen = {}

    async def upload(request):
        seen["collection"] = request.collection_name

    monkeypatch.setattr(dispatch, "upload_weibo_video", upload)

    code = asyncio.run(
        dispatch.dispatch_simple_video(
            _args(platform="weibo", collection="合集"),
            "Weibo",
            dispatch.login_weibo_account,
            dispatch.check_weibo_account,
            dispatch.upload_weibo_video,
            dispatch.WeiboVideoUploadRequest,
        )
    )

    assert code == 0
    assert seen["collection"] == "合集"


def test_simple_video_platform_without_collection_support(captured, monkeypatch):
    async def upload(request):
        return None

    monkeypatch.setattr(dispatch, "upload_hupu_video", upload)

    code = asyncio.run(
        dispatch.dispatch_simple_video(
            _args(platform="hupu"),
            "Hupu",
            dispatch.login_hupu_account,
            dispatch.check_hupu_account,
            dispatch.upload_hupu_video,
            dispatch.HupuVideoUploadRequest,
            with_collection=False,
        )
    )

    assert code == 0


def test_dispatch_routes_by_platform_and_rejects_unknown(captured):
    assert asyncio.run(dispatch.dispatch(_args(platform="douyin"))) == 0

    with pytest.raises(RuntimeError, match="Unsupported platform: weibo-x"):
        asyncio.run(dispatch.dispatch(_args(platform="weibo-x")))

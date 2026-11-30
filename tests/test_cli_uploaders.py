"""CLI 上传封装：账号准备 → 构造发布器 → 执行。"""

import asyncio
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from sau_cli import models, uploaders, uploaders_extra


@pytest.fixture
def account_file(tmp_path, monkeypatch):
    """让所有 resolve_account_file 落到临时文件，并默认已存在。"""
    path = tmp_path / "account.json"
    path.write_text("{}", encoding="utf-8")
    for module in (uploaders, uploaders_extra):
        monkeypatch.setattr(module, "resolve_account_file", lambda *_args: path)
    return path


class _App:
    """发布器替身：记录构造参数，并暴露各平台自己的执行方法。"""

    instances = []

    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        _App.instances.append(self)

    async def douyin_upload_video(self):
        self.called = "douyin_upload_video"

    async def douyin_upload_note(self):
        self.called = "douyin_upload_note"

    async def main(self):
        self.called = "main"

    async def tencent_upload_video(self):
        self.called = "tencent_upload_video"


@pytest.fixture(autouse=True)
def reset_apps():
    _App.instances.clear()
    yield
    _App.instances.clear()


def _douyin_request(**overrides):
    base = dict(
        account_name="小号",
        video_file=Path("a.mp4"),
        title="标题",
        description="描述",
        tags=["标签"],
        publish_date=0,
    )
    base.update(overrides)
    return models.DouyinVideoUploadRequest(**base)


def test_douyin_video_upload_passes_thumbnails_and_product(account_file, monkeypatch):
    async def ready(_file, handle=False):
        return True

    monkeypatch.setattr(uploaders, "douyin_setup", ready)
    monkeypatch.setattr(uploaders, "DouYinVideo", _App)

    request = _douyin_request(
        thumbnail_file=Path("cover.png"),
        product_link="https://a/product",
        product_title="商品",
    )
    result = asyncio.run(uploaders.upload_video(request))

    app = _App.instances[0]
    assert result == account_file
    assert app.kwargs["thumbnail_portrait_path"] == "cover.png"
    assert app.kwargs["thumbnail_landscape_path"] is None
    assert app.kwargs["productLink"] == "https://a/product"
    assert app.called == "douyin_upload_video"


def test_douyin_video_upload_requires_cookie(account_file, monkeypatch):
    async def not_ready(_file, handle=False):
        return False

    monkeypatch.setattr(uploaders, "douyin_setup", not_ready)

    with pytest.raises(RuntimeError, match="cookie is missing or expired"):
        asyncio.run(uploaders.upload_video(_douyin_request()))


def test_douyin_note_upload_passes_images(account_file, monkeypatch):
    async def ready(_file, handle=False):
        return True

    monkeypatch.setattr(uploaders, "douyin_setup", ready)
    monkeypatch.setattr(uploaders, "DouYinNote", _App)

    request = models.DouyinNoteUploadRequest(
        account_name="小号",
        image_files=[Path("1.png"), Path("2.png")],
        title="标题",
        note="正文",
        tags=["标签"],
        publish_date=0,
    )
    asyncio.run(uploaders.upload_note(request))

    assert _App.instances[0].kwargs["image_paths"] == ["1.png", "2.png"]
    assert _App.instances[0].called == "douyin_upload_note"


def test_kuaishou_video_upload_sets_thumbnail(account_file, monkeypatch):
    async def ready(_file, handle=False):
        return True

    monkeypatch.setattr(uploaders, "ks_setup", ready)
    monkeypatch.setattr(uploaders, "KSVideo", _App)

    request = models.KuaishouVideoUploadRequest(
        account_name="小号",
        video_file=Path("a.mp4"),
        title="标题",
        description="描述",
        tags=[],
        publish_date=0,
        thumbnail_file=Path("cover.png"),
    )
    asyncio.run(uploaders.upload_kuaishou_video(request))

    assert _App.instances[0].kwargs["thumbnail_path"] == "cover.png"


def test_kuaishou_note_upload_requires_cookie(account_file, monkeypatch):
    async def not_ready(_file, handle=False):
        return False

    monkeypatch.setattr(uploaders, "ks_setup", not_ready)
    request = models.KuaishouNoteUploadRequest(
        account_name="小号",
        image_files=[Path("1.png")],
        title="标题",
        note="正文",
        tags=[],
        publish_date=0,
    )

    with pytest.raises(RuntimeError, match="Kuaishou cookie"):
        asyncio.run(uploaders.upload_kuaishou_note(request))


def test_xiaohongshu_video_and_note(account_file, monkeypatch):
    async def ready(_file, handle=False):
        return True

    monkeypatch.setattr(uploaders, "xiaohongshu_setup", ready)
    monkeypatch.setattr(uploaders, "XiaoHongShuVideo", _App)
    monkeypatch.setattr(uploaders, "XiaoHongShuNote", _App)

    video = models.XiaohongshuVideoUploadRequest(
        account_name="小号", video_file=Path("a.mp4"), title="t", description="d", tags=[], publish_date=0
    )
    note = models.XiaohongshuNoteUploadRequest(
        account_name="小号", image_files=[Path("1.png")], title="t", note="正文", tags=[], publish_date=0
    )
    asyncio.run(uploaders.upload_xiaohongshu_video(video))
    asyncio.run(uploaders.upload_xiaohongshu_note(note))

    assert _App.instances[0].kwargs["thumbnail_path"] is None
    assert _App.instances[1].kwargs["note"] == "正文"


def test_tencent_video_upload(account_file, monkeypatch):
    async def ready(_file, handle=False):
        return True

    monkeypatch.setattr(uploaders_extra, "tencent_setup", ready)
    monkeypatch.setattr(uploaders_extra, "TencentVideo", _App)

    request = models.TencentVideoUploadRequest(
        account_name="小号", video_file=Path("a.mp4"), title="t", description="d", tags=[], publish_date=0
    )
    asyncio.run(uploaders_extra.upload_tencent_video(request))

    assert _App.instances[0].called == "tencent_upload_video"


def test_youtube_video_upload(account_file, monkeypatch):
    async def ready(_file, handle=False):
        return True

    monkeypatch.setattr(uploaders_extra, "youtube_setup", ready)
    monkeypatch.setattr(uploaders_extra, "YouTubeVideo", _App)

    request = models.YouTubeVideoUploadRequest(
        account_name="小号", video_file=Path("a.mp4"), title="t", description="d", tags=[]
    )
    asyncio.run(uploaders_extra.upload_youtube_video(request))

    assert _App.instances[0].kwargs["visibility"] == "public"


def test_bilibili_upload_builds_command(account_file, monkeypatch):
    calls = []

    def fake_run(arguments):
        calls.append(arguments)
        return subprocess.CompletedProcess(arguments, 0, "ok", "")

    monkeypatch.setattr(uploaders_extra, "run_biliup_command", fake_run)
    request = models.BilibiliVideoUploadRequest(
        account_name="小号",
        video_file=Path("a.mp4"),
        title="t",
        description="d",
        tags=["一", "二"],
        publish_date=datetime(2026, 1, 1, 9, 0),
        tid=21,
        thumbnail_file=Path("cover.png"),
    )

    asyncio.run(uploaders_extra.upload_bilibili_video(request))

    arguments = calls[0]
    assert arguments[:4] == ["-u", str(account_file), "upload", "a.mp4"]
    assert "--tag" in arguments and "一,二" in arguments
    assert "--dtime" in arguments


def test_bilibili_upload_reports_failure(account_file, monkeypatch):
    monkeypatch.setattr(
        uploaders_extra,
        "run_biliup_command",
        lambda arguments: subprocess.CompletedProcess(arguments, 1, "", "登录态失效"),
    )
    request = models.BilibiliVideoUploadRequest(
        account_name="小号", video_file=Path("a.mp4"), title="t", description="d", tags=[], publish_date=0, tid=1
    )

    with pytest.raises(RuntimeError, match="登录态失效"):
        asyncio.run(uploaders_extra.upload_bilibili_video(request))


def test_bilibili_upload_requires_account_file(tmp_path, monkeypatch):
    missing = tmp_path / "none.json"
    monkeypatch.setattr(uploaders_extra, "resolve_account_file", lambda *_args: missing)

    request = models.BilibiliVideoUploadRequest(
        account_name="小号", video_file=Path("a.mp4"), title="t", description="d", tags=[], publish_date=0, tid=1
    )

    with pytest.raises(RuntimeError, match="account file is missing"):
        asyncio.run(uploaders_extra.upload_bilibili_video(request))

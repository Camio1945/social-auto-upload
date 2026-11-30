"""WebUI 发布入口：文件 × 账号的循环与各平台发布器参数。"""

import asyncio
from pathlib import Path

import pytest

from myUtils import postVideo


class _App:
    instances = []

    def __init__(self, *args):
        self.args = args
        _App.instances.append(self)

    async def main(self):
        self.called = "main"

    async def douyin_upload_video(self):
        self.called = "douyin_upload_video"


@pytest.fixture(autouse=True)
def fake_platforms(monkeypatch):
    """把 asyncio.run 与四个发布器都换成记录器，不真的开浏览器。"""
    _App.instances.clear()
    real_run = asyncio.run
    monkeypatch.setattr(postVideo.asyncio, "run", lambda coro, **_: real_run(coro))
    for name in ("TencentVideo", "DouYinVideo", "KSVideo", "XiaoHongShuVideo"):
        monkeypatch.setattr(postVideo, name, _App)
    yield
    _App.instances.clear()


def test_tencent_publishes_each_file_to_each_account(tmp_path, monkeypatch):
    monkeypatch.setattr(postVideo, "BASE_DIR", tmp_path)

    postVideo.post_video_tencent("标题", ["a.mp4"], ["#标签"], ["one.json", "two.json"])

    assert len(_App.instances) == 2
    title, file_path, tags, _date, cookie, category, is_draft = _App.instances[0].args
    assert title == "标题"
    assert Path(file_path) == tmp_path / "videoFile" / "a.mp4"
    assert cookie == tmp_path / "cookiesFile" / "one.json"
    assert tags == ["#标签"]
    assert (category, is_draft) == (postVideo.TencentZoneTypes.LIFESTYLE.value, False)
    assert _App.instances[0].called == "main"


def test_douyin_passes_thumbnail_and_product(tmp_path, monkeypatch):
    monkeypatch.setattr(postVideo, "BASE_DIR", tmp_path)

    postVideo.post_video_DouYin(
        "标题", ["a.mp4"], [], ["one.json"],
        thumbnail_path="cover.png", productLink="https://a/p", productTitle="商品",
    )

    app = _App.instances[0]
    assert app.args[5:8] == ("cover.png", "https://a/p", "商品")
    assert app.called == "douyin_upload_video"


def test_kuaishou_and_xiaohongshu_keep_platform_signatures(tmp_path, monkeypatch):
    monkeypatch.setattr(postVideo, "BASE_DIR", tmp_path)

    postVideo.post_video_ks("标题", ["a.mp4"], [], ["one.json"])
    postVideo.post_video_xhs("标题", ["a.mp4"], [], ["one.json"])

    assert len(_App.instances[0].args) == 5
    assert len(_App.instances[1].args) == 5
    # 小红书沿用 Path 传入，其余平台转成字符串
    assert isinstance(_App.instances[1].args[1], Path)
    assert isinstance(_App.instances[0].args[1], str)


def test_no_files_or_accounts_publishes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(postVideo, "BASE_DIR", tmp_path)

    postVideo.post_video_tencent("标题", [], [], ["one.json"])
    postVideo.post_video_tencent("标题", ["a.mp4"], [], [])

    assert _App.instances == []

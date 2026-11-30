"""CLI 入口：子命令注册与异常出口。"""

import argparse

import pytest

from sau_cli import app


@pytest.fixture(scope="module")
def parser():
    return app.build_parser()


def _parse(parser, argv):
    return parser.parse_args(argv)


def test_login_and_check_actions_parse(parser):
    login = _parse(parser, ["douyin", "login", "--account", "小号"])
    check = _parse(parser, ["kuaishou", "check", "--account", "小号"])

    assert (login.platform, login.action) == ("douyin", "login")
    assert check.action == "check"


def test_video_upload_options_parse(parser, tmp_path):
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x")

    args = _parse(
        parser,
        [
            "douyin", "upload-video",
            "--account", "小号",
            "--file", str(video),
            "--title", "标题",
            "--thumbnail-landscape", str(video),
            "--product-link", "https://a/p",
        ],
    )

    assert args.file == video
    assert args.product_link == "https://a/p"
    assert args.headless is True


def test_note_upload_options_parse(parser, tmp_path):
    image = tmp_path / "a.png"
    image.write_bytes(b"x")

    args = _parse(
        parser, ["kuaishou", "upload-note", "--account", "小号", "--images", str(image), "--title", "标题"]
    )

    assert args.images == [image]
    assert args.action == "upload-note"


def test_bilibili_requires_desc_and_tid(parser):
    with pytest.raises(SystemExit):
        _parse(parser, ["bilibili", "upload-video", "--account", "a", "--file", "nope"])


def test_simple_platforms_parse(parser, tmp_path):
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x")
    common = ["upload-video", "--account", "小号", "--file", str(video), "--title", "标题"]

    assert _parse(parser, ["alipay", *common]).collection is None
    assert _parse(parser, ["hupu", *common]).platform == "hupu"
    assert _parse(parser, ["youtube", *common]).visibility == "public"


def test_hupu_has_no_collection_option(parser, tmp_path):
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x")

    with pytest.raises(SystemExit):
        _parse(
            parser,
            ["hupu", "upload-video", "--account", "a", "--file", str(video), "--title", "t", "--collection", "x"],
        )


def test_main_returns_zero_on_success(monkeypatch):
    async def ok(_args):
        return 0

    monkeypatch.setattr(app, "dispatch", ok)
    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", lambda self, argv=None: argparse.Namespace())

    assert app.main([]) == 0


def test_main_prints_error_and_returns_one(monkeypatch, capsys):
    async def boom(_args):
        raise RuntimeError("不支持的平台")

    monkeypatch.setattr(app, "dispatch", boom)
    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", lambda self, argv=None: argparse.Namespace())

    assert app.main([]) == 1
    assert "不支持的平台" in capsys.readouterr().err

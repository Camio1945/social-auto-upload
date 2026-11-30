"""所有 uploader 共用的文件与定时校验。"""

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from uploader.base_video import BaseVideoUploader


def test_validate_video_accepts_supported_extension(tmp_path):
    video = tmp_path / "a.MP4"
    video.write_bytes(b"x")

    assert BaseVideoUploader.validate_video_file(video) == video.resolve()
    assert BaseVideoUploader.validate_video_file(str(video)) == video.resolve()


def test_validate_video_rejects_missing_or_directory(tmp_path):
    with pytest.raises(FileNotFoundError, match="视频文件不存在"):
        BaseVideoUploader.validate_video_file(tmp_path / "none.mp4")

    with pytest.raises(ValueError, match="视频路径不是文件"):
        BaseVideoUploader.validate_video_file(tmp_path)


def test_validate_video_rejects_unknown_extension(tmp_path):
    bad = tmp_path / "a.txt"
    bad.write_text("x", encoding="utf-8")

    with pytest.raises(ValueError, match="不支持的视频格式"):
        BaseVideoUploader.validate_video_file(bad)


def test_validate_image_reports_image_wording(tmp_path):
    image = tmp_path / "a.png"
    image.write_bytes(b"x")
    bad = tmp_path / "a.gif"
    bad.write_bytes(b"x")

    assert BaseVideoUploader.validate_image_file(image) == image.resolve()
    with pytest.raises(ValueError, match="不支持的图片格式"):
        BaseVideoUploader.validate_image_file(bad)


@pytest.mark.parametrize("value", [None, 0])
def test_validate_publish_date_passes_immediate(value):
    assert BaseVideoUploader.validate_publish_date(value) == 0


def test_validate_publish_date_rejects_wrong_type():
    with pytest.raises(TypeError):
        BaseVideoUploader.validate_publish_date("2026-01-01")


def test_validate_publish_date_requires_lead_time():
    with pytest.raises(ValueError, match="必须晚于当前时间"):
        BaseVideoUploader.validate_publish_date(datetime.now() - timedelta(minutes=1))

    with pytest.raises(ValueError, match="必须大于当前时间 2 小时"):
        BaseVideoUploader.validate_publish_date(datetime.now() + timedelta(minutes=30))


def test_validate_publish_date_accepts_future_time():
    future = datetime.now() + timedelta(hours=3)

    assert BaseVideoUploader.validate_publish_date(future) == future


def test_path_like_objects_are_supported(tmp_path):
    image = tmp_path / "a.jpg"
    image.write_bytes(b"x")

    assert BaseVideoUploader.validate_image_file(Path(image)) == image.resolve()

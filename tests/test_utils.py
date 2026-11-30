"""utils 里的纯逻辑：重试装饰器、定时生成、二维码读写。"""

import asyncio
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import segno

from utils import files_times, login_qrcode, network


def _run(coro):
    return asyncio.run(coro)


def test_async_retry_returns_first_success():
    calls = []

    @network.async_retry()
    async def work():
        calls.append(1)
        return "ok"

    assert _run(work()) == "ok"
    assert calls == [1]


def test_async_retry_retries_until_success(monkeypatch):
    monkeypatch.setattr(network.asyncio, "sleep", _noop_sleep)
    attempts = []

    @network.async_retry()
    async def work():
        attempts.append(1)
        if len(attempts) < 3:
            raise ValueError("还没好")
        return "ok"

    assert _run(work()) == "ok"
    assert len(attempts) == 3


def test_async_retry_gives_up_after_max_retries(monkeypatch):
    monkeypatch.setattr(network.asyncio, "sleep", _noop_sleep)

    @network.async_retry(max_retries=2)
    async def work():
        raise ValueError("一直失败")

    with pytest.raises(Exception, match="Failed after 2 retries"):
        _run(work())


def test_async_retry_stops_on_timeout(monkeypatch):
    monkeypatch.setattr(network.asyncio, "sleep", _noop_sleep)
    clock = iter([0, 0, 100, 100, 100, 100])
    monkeypatch.setattr(network.time, "time", lambda: next(clock))

    @network.async_retry(timeout=10)
    async def work():
        raise ValueError("超时")

    with pytest.raises(TimeoutError, match="exceeded 10 seconds"):
        _run(work())


async def _noop_sleep(_seconds):
    return None


def test_get_absolute_path_joins_base_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(files_times, "BASE_DIR", tmp_path)

    assert files_times.get_absolute_path("a.mp4", "videoFile") == str(tmp_path / "videoFile" / "a.mp4")


def test_get_title_and_hashtags_reads_txt(tmp_path):
    txt = tmp_path / "a.txt"
    txt.write_text("标题\n#话题 一 #话题二\n", encoding="utf-8")

    title, tags = files_times.get_title_and_hashtags(str(tmp_path / "a.mp4"))

    assert title == "标题"
    assert tags == ["话题", "一", "话题二"]


@pytest.mark.parametrize(("videos_per_day", "daily_times"), [(0, None), (6, [6, 11])])
def test_generate_schedule_validates_input(videos_per_day, daily_times):
    with pytest.raises(ValueError):
        files_times.generate_schedule_time_next_day(1, videos_per_day, daily_times)


def test_generate_schedule_starts_next_day_and_follows_daily_times():
    before = datetime.now()
    schedule = files_times.generate_schedule_time_next_day(3, videos_per_day=2, daily_times=[9, 18])

    assert len(schedule) == 3
    assert [item.hour for item in schedule] == [9, 18, 9]
    assert schedule[0].date() == (before + timedelta(days=1)).date()
    assert schedule[2].date() == (before + timedelta(days=2)).date()


def test_generate_schedule_returns_timestamps():
    schedule = files_times.generate_schedule_time_next_day(1, timestamps=True)

    assert isinstance(schedule[0], int)
    assert schedule[0] > int(time.time())


def test_build_login_qrcode_path_keeps_directory():
    path = login_qrcode.build_login_qrcode_path("cookies/douyin.json")

    assert Path(path).parent.name == "cookies"
    assert Path(path).name.startswith("douyin_login_qrcode_")
    assert Path(path).suffix == ".png"


def test_save_data_url_image_writes_bytes(tmp_path):
    target = tmp_path / "nested" / "qr.png"

    saved = login_qrcode.save_data_url_image("data:image/png;base64,aGVsbG8=", target)

    assert saved == target
    assert target.read_bytes() == b"hello"


@pytest.mark.parametrize("data_url", ["https://a/qr.png", "data:image/png,plain"])
def test_save_data_url_image_rejects_bad_payload(tmp_path, data_url):
    with pytest.raises(ValueError):
        login_qrcode.save_data_url_image(data_url, tmp_path / "qr.png")


def test_remove_qrcode_file_handles_missing_and_present(tmp_path):
    assert login_qrcode.remove_qrcode_file(None) is False
    assert login_qrcode.remove_qrcode_file(tmp_path / "none.png") is False

    qr = tmp_path / "qr.png"
    qr.write_bytes(b"x")
    assert login_qrcode.remove_qrcode_file(qr) is True
    assert not qr.exists()


def test_decode_qrcode_from_path_reads_generated_image(tmp_path):
    qr_path = tmp_path / "qr.png"
    segno.make("https://example.com/login", error="L").save(qr_path, scale=4)

    assert login_qrcode.decode_qrcode_from_path(qr_path) == "https://example.com/login"


def test_decode_qrcode_from_path_returns_none_for_broken_input(tmp_path):
    assert login_qrcode.decode_qrcode_from_path(tmp_path / "missing.png") is None

    blank = tmp_path / "blank.png"
    blank.write_bytes(b"not an image")
    assert login_qrcode.decode_qrcode_from_path(blank) is None


def test_print_terminal_qrcode_falls_back_to_ascii(tmp_path, monkeypatch):
    calls = []

    class _BrokenQr:
        def terminal(self, **_kwargs):
            raise UnicodeEncodeError("gbk", "▄", 0, 1, "illegal multibyte sequence")

    monkeypatch.setattr(login_qrcode.segno, "make", lambda *_args, **_kwargs: _BrokenQr())
    monkeypatch.setattr(login_qrcode, "_print_ascii_qrcode", calls.append)

    login_qrcode.print_terminal_qrcode("https://example.com", tmp_path / "qr.png", "快手")

    assert len(calls) == 1


def test_ascii_qrcode_printer_writes_matrix(capsys):
    class _Qr:
        matrix = [[1, 0], [0, 1]]

    login_qrcode._print_ascii_qrcode(_Qr())

    assert "##" in capsys.readouterr().out

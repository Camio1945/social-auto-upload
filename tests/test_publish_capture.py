"""发布结果捕获：从平台提交接口的响应里挑出作品 ID。"""

import asyncio
import json

import pytest

from myUtils import publish_capture


class _FakeResponse:
    def __init__(self, url, payload=None, body=None, content_type="application/json; charset=utf-8"):
        self.url = url
        self.headers = {"content-type": content_type}
        self._payload = payload
        self._body = body

    async def json(self):
        return self._payload

    async def text(self):
        return self._body


class _FakePage:
    def __init__(self):
        self.handlers = []

    def on(self, event, handler):
        self.handlers.append((event, handler))


@pytest.fixture(autouse=True)
def clear_capture():
    publish_capture.end()
    yield
    publish_capture.end()


def _consume(response):
    return asyncio.run(publish_capture._consume(response))


def test_contains_preferred_id_from_json_body():
    publish_capture.begin(3)
    response = _FakeResponse(
        "https://creator.douyin.com/janus/douyin/creator/pc/work_list/create",
        payload={"data": {"aweme_id": "7345678901234567890", "statistics": {"play_count": 3}}},
    )

    _consume(response)

    assert publish_capture.end() == "7345678901234567890"


def test_contains_noop_when_capture_inactive():
    response = _FakeResponse("https://creator.douyin.com/create", payload={"aweme_id": "7345678901"})

    _consume(response)

    assert publish_capture.is_active() is False


def test_ignores_unknown_platform_and_unrelated_urls():
    publish_capture.begin(1)
    _consume(_FakeResponse("https://creator.douyin.com/create", payload={"aweme_id": "7345678901"}))
    assert publish_capture.end() == ""

    publish_capture.begin(3)
    _consume(_FakeResponse("https://example.com/create", payload={"aweme_id": "7345678901"}))
    _consume(_FakeResponse("https://creator.douyin.com/other", payload={"aweme_id": "7345678901"}))
    assert publish_capture.end() == ""


def test_parses_plain_text_json_and_skips_broken_body():
    publish_capture.begin(2)
    _consume(
        _FakeResponse(
            "https://channels.weixin.qq.com/post_create",
            body=json.dumps({"data": {"objectId": "14941130915890399732"}}),
            content_type="text/plain",
        )
    )
    assert publish_capture.end() == "14941130915890399732"

    publish_capture.begin(2)
    _consume(_FakeResponse("https://channels.weixin.qq.com/post_create", body="{oops", content_type="text/plain"))
    assert publish_capture.end() == ""


def test_stops_when_publish_finished_during_read():
    publish_capture.begin(4)

    class _EndsCapture(_FakeResponse):
        async def json(self):
            publish_capture.end()
            return {"data": {"photoId": "3xabcdefgh"}}

    _consume(_EndsCapture("https://cp.kuaishou.com/publish"))

    assert publish_capture.end() == ""


def test_walk_limits_depth_and_list_length():
    deep = value = {}
    for _ in range(publish_capture.MAX_DEPTH + 2):
        value["child"] = {}
        value = value["child"]
    value["awemeid"] = "7345678901234567890"

    payload = {"items": [{"awemeid": f"73456789012345678{index:02d}"} for index in range(60)]}

    assert dict(publish_capture._walk(deep)) == {}
    collected = [key for key, _value in publish_capture._walk(payload)]
    assert len(collected) == 50


def test_attach_requires_active_capture():
    page = _FakePage()
    publish_capture.attach(page)
    assert page.handlers == []


def test_attach_handler_skips_finished_capture_and_async_errors(monkeypatch):
    publish_capture.begin(3)
    page = _FakePage()
    publish_capture.attach(page)
    _event, handler = page.handlers[0]

    publish_capture.end()
    handler(_FakeResponse("https://creator.douyin.com/create", payload={}))

    publish_capture.begin(3)

    def boom():
        raise RuntimeError("no running loop")

    monkeypatch.setattr(publish_capture.asyncio, "get_running_loop", boom)
    handler(_FakeResponse("https://creator.douyin.com/create", payload={}))


def test_attach_schedules_task_and_flush_waits(monkeypatch):
    async def scenario():
        publish_capture.begin(3)
        page = _FakePage()
        publish_capture.attach(page)
        _event, handler = page.handlers[0]

        handler(_FakeResponse("https://creator.douyin.com/create", payload={"aweme_id": "7345678901234567890"}))
        await publish_capture.flush(1)
        return publish_capture.end()

    assert asyncio.run(scenario()) == "7345678901234567890"


def test_flush_without_capture_or_tasks():
    asyncio.run(publish_capture.flush())
    publish_capture.begin(3)
    asyncio.run(publish_capture.flush())


def test_end_falls_back_to_first_captured_id():
    publish_capture.begin(3)
    publish_capture._capture()["ids"].extend([("itemid", "7345678901234567891")])

    assert publish_capture.end() == "7345678901234567891"
    assert publish_capture.end() == ""


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("7345678901234567890", True),
        ("export/R2FzbV9leHBvcnRfaWQ", True),
        ("export/abc", False),
        ("1234", False),
        ("x" * 65, False),
        (None, False),
        (True, False),
        ("has space", False),
    ],
)
def test_looks_like_id_rules(value, expected):
    assert publish_capture._looks_like_id(value) is expected

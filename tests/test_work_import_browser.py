"""作品列表抓取：响应收集、去重合并与翻页终止条件。"""

import asyncio

import pytest

from myUtils.work_import import browser


class _Response:
    def __init__(self, url, body=None, broken=False):
        self.url = url
        self._body = body
        self._broken = broken

    async def json(self):
        if self._broken:
            raise ValueError("响应体没读完")
        return self._body


class _Page:
    def __init__(self):
        self.goto_calls = []
        self.handlers = {}
        self.wheels = 0
        self.timeouts = 0
        self.mouse = self

    def on(self, event, handler):
        self.handlers[event] = handler

    async def goto(self, url, **_kwargs):
        self.goto_calls.append(url)

    async def wait_for_timeout(self, _ms):
        self.timeouts += 1

    async def wheel(self, *_args):
        self.wheels += 1


def _source(parse=None, total=None):
    return browser.WorkSource(
        platform_type=3,
        name="抖音",
        url="https://creator.douyin.com/manage",
        url_marker="/work_list",
        parse=parse or (lambda payload: payload.get("items") or []),
        total=total or (lambda payload: payload.get("total") or 0),
    )


def test_handle_ignores_unrelated_responses():
    collector = browser.PayloadCollector("/work_list")

    asyncio.run(_handle(collector, _Response("https://other/api", {"items": []})))

    assert collector.payloads == []


async def _handle(collector, response):
    collector.handle(response)
    await collector.settle()


def test_capture_keeps_only_dict_payloads():
    collector = browser.PayloadCollector("/work_list")

    asyncio.run(_handle(collector, _Response("https://a/work_list", {"items": [{"work_id": 1}]})))
    asyncio.run(_handle(collector, _Response("https://a/work_list", [1, 2])))
    asyncio.run(_handle(collector, _Response("https://a/work_list", broken=True)))

    assert collector.payloads == [{"items": [{"work_id": 1}]}]


def test_settle_without_pending_returns_immediately():
    asyncio.run(browser.PayloadCollector("/x").settle())


def test_items_merges_pages_and_skips_empty_ids():
    collector = browser.PayloadCollector("/work_list")
    collector.payloads = [
        {"items": [{"work_id": "a", "title": "旧"}, {"work_id": ""}]},
        {"items": [{"work_id": "a", "title": "新"}, {"work_id": "b"}]},
    ]

    merged = collector.items(_source())

    assert merged["a"]["title"] == "新"
    assert sorted(merged) == ["a", "b"]


def test_total_takes_largest_positive_value():
    collector = browser.PayloadCollector("/work_list")
    collector.payloads = [{"total": 0}, {"total": 12}, {"total": 7}, {"total": "x"}]

    assert collector.total(_source()) == 12
    assert browser.PayloadCollector("/x").total(_source()) == 0


def test_load_all_pages_stops_when_all_loaded():
    page = _Page()
    collector = browser.PayloadCollector("/work_list")
    collector.payloads = [{"items": [{"work_id": "a"}], "total": 1}]

    asyncio.run(browser._load_all_pages(page, collector, _source(), rounds=5))

    assert page.goto_calls == ["https://creator.douyin.com/manage"]
    assert page.wheels == 0


def test_load_all_pages_stops_when_no_progress():
    page = _Page()
    collector = browser.PayloadCollector("/work_list")
    collector.payloads = [{"items": [{"work_id": "a"}], "total": 9}]

    asyncio.run(browser._load_all_pages(page, collector, _source(), rounds=5))

    assert page.wheels == 1


def test_load_all_pages_scrolls_when_total_unknown():
    page = _Page()
    collector = browser.PayloadCollector("/work_list")
    collector.payloads = [{"items": [{"work_id": "a"}], "total": 0}]

    asyncio.run(browser._load_all_pages(page, collector, _source(), rounds=3))

    assert page.wheels == 3


def _patch_browser(monkeypatch, page):
    """把 collect_works 用到的浏览器对象全部换成替身。"""
    seen = {"page": page}

    class _Browser:
        async def new_context(self, **_kwargs):
            return _Context(page)

        async def close(self):
            seen["closed"] = True

    class _Context:
        def __init__(self, page):
            self.page = page

        async def add_init_script(self, *_args, **_kwargs):
            return None

        async def new_page(self):
            return page

    class _Chromium:
        async def launch(self, **_kwargs):
            return _Browser()

    class _Playwright:
        chromium = _Chromium()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return False

    async def passthrough(context, **_kwargs):
        return context

    monkeypatch.setattr(browser, "async_playwright", lambda: _Playwright())
    monkeypatch.setattr(browser, "set_init_script", passthrough)
    return seen


def test_collect_works_sorts_by_publish_time(monkeypatch):
    items = [
        {"work_id": "new", "published_ts": 200},
        {"work_id": "old", "published_ts": 100},
        {"work_id": "unknown"},
    ]
    _patch_browser(monkeypatch, _Page())

    async def feed(_page, collector, _source, _rounds):
        collector.payloads = [{"items": items}]

    monkeypatch.setattr(browser, "_load_all_pages", feed)

    works = asyncio.run(browser.collect_works(_source(parse=lambda payload: payload["items"]), "cookie.json"))

    assert [work["work_id"] for work in works] == ["unknown", "old", "new"]


async def _noop_load(*_args, **_kwargs):
    return None


def test_collect_works_attaches_response_handler(monkeypatch):
    seen_events = {}

    class _RecordingPage(_Page):
        def on(self, event, handler):
            seen_events["event"] = event
            seen_events["handler"] = handler

    seen = _patch_browser(monkeypatch, _RecordingPage())
    monkeypatch.setattr(browser, "_load_all_pages", _noop_load)

    asyncio.run(browser.collect_works(_source(), "cookie.json", headless=True))

    assert seen_events["event"] == "response"
    assert seen["closed"] is True


def test_work_source_is_frozen():
    source = _source()
    with pytest.raises(Exception):
        source.name = "别的"

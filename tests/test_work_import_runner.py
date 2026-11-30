"""回填流程：串记录、预演打印与入库。"""

import pytest

from myUtils.work_import import runner


def _work(work_id, title, ts):
    return {"work_id": work_id, "title": title, "published_ts": ts, "plays": 1}


def test_format_time_uses_local_seconds():
    assert runner.format_time(0).startswith("1970-01-01")


def test_platform_url_is_empty_without_match():
    assert runner._platform_url(4, None) == ""
    assert "photoId=3xabc" in runner._platform_url(4, _work("3xabc", "t", 0))


def test_build_records_links_matching_platforms_and_sorts_by_time():
    works = {
        3: [_work("7345678901234567891", "第二条", 2000), _work("7345678901234567890", "第一条", 1000)],
        4: [_work("3xabc", "第一条", 1100)],
        2: [],
    }

    records = runner.build_records(works)

    assert [record["title"] for record in records] == ["第一条", "第二条"]
    first, second = records
    assert first["batch_id"] == "import-douyin-7345678901234567890"
    assert "work-detail/7345678901234567890" in first["links"]["douyinUrl"]
    assert "photoId=3xabc" in first["links"]["kuaishouUrl"]
    assert first["links"]["wechatUrl"] == ""
    assert first["missing"] == ["wechatUrl"]
    assert second["missing"] == ["kuaishouUrl", "wechatUrl"]


def test_build_records_handles_empty_sources():
    assert runner.build_records({}) == []


def test_describe_records_marks_missing_platforms():
    record = {
        "published_at": "2026-01-01 10:00:00",
        "title": "标题",
        "links": {"kuaishouUrl": "https://a", "wechatUrl": ""},
    }

    assert runner.describe_records([record]) == [" 1. 2026-01-01 10:00:00 | 标题 | 快手有 / 视频号缺"]


def test_save_records_counts_successes(monkeypatch):
    records = [
        {"title": "甲", "batch_id": "b1", "published_at": "t", "links": {}},
        {"title": "乙", "batch_id": "b2", "published_at": "t", "links": {}},
    ]
    saved_titles = []

    def fake_save(title, batch_id, published_at, account_name, links):
        saved_titles.append((title, account_name))
        return title == "甲"

    monkeypatch.setattr(runner, "record_imported_work", fake_save)

    assert runner.save_records(records, "小号") == 1
    assert saved_titles == [("甲", "小号"), ("乙", "小号")]


@pytest.fixture
def fake_fetch(monkeypatch):
    async def fetch(account_name="", headless=False):
        works = {3: [_work("7345678901234567890", "标题", 1000)], 4: [], 2: []}
        return works, {3: "抖音号"}

    monkeypatch.setattr(runner, "fetch_all", fetch)
    return fetch


def test_run_import_preview_does_not_write(fake_fetch, monkeypatch):
    def boom(*_args):
        raise AssertionError("预演模式不应写库")

    monkeypatch.setattr(runner, "save_records", boom)

    records = runner.run_import("抖音号")

    assert len(records) == 1
    assert records[0]["missing"]


def test_run_import_apply_writes_with_douyin_owner(fake_fetch, monkeypatch):
    seen = []
    monkeypatch.setattr(runner, "save_records", lambda records, owner: seen.append((len(records), owner)) or 1)

    runner.run_import("其它名字", apply=True)

    assert seen == [(1, "抖音号")]


def test_run_import_falls_back_to_given_account_when_owner_missing(monkeypatch):
    async def fetch(account_name="", headless=False):
        return {3: [_work("7345678901234567890", "标题", 1000)]}, {}

    monkeypatch.setattr(runner, "fetch_all", fetch)
    monkeypatch.setattr(runner, "save_records", lambda records, owner: 1)
    monkeypatch.setattr(runner, "describe_records", lambda records: [])

    runner.run_import("指定账号", apply=True)


def test_fetch_all_collects_each_platform(monkeypatch, tmp_path):
    cookie = tmp_path / "cookie.json"
    calls = []

    monkeypatch.setattr(runner, "load_account", lambda platform, name: (cookie, f"账号{platform}"))

    async def collect(source, account_file, headless=False):
        calls.append((source.platform_type, headless))
        return [_work(f"{source.platform_type}abc", source.name, 0)]

    monkeypatch.setattr(runner, "collect_works", collect)

    works, owners = __import__("asyncio").run(runner.fetch_all("", headless=True))

    assert calls == [(3, True), (4, True), (2, True)]
    assert sorted(works) == [2, 3, 4]
    assert owners[3] == "账号3"
